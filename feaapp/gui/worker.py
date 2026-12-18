"""Runs long jobs (reading geometry, meshing, solving) off the main window thread."""
import traceback

from PySide6.QtCore import QThread, Signal


class Worker(QThread):
    log = Signal(str)
    finished_ok = Signal(object)
    failed = Signal(str, str)     # friendly message, details

    def __init__(self, fn, *args, parent=None):
        super().__init__(parent)
        self.fn = fn
        self.args = args
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def cancelled(self):
        return self._cancel

    def run(self):
        from ..solver import Cancelled
        try:
            out = self.fn(*self.args, log=self.log.emit, cancel=self.cancelled)
            self.finished_ok.emit(out)
        except Cancelled:
            self.failed.emit("Stopped.", "")
        except MemoryError:
            self.failed.emit("The computer ran out of memory. Use a coarser mesh, or "
                             "refine only where it matters.", traceback.format_exc())
        except Exception as e:      # shown to the user, with details for a bug report
            from ..model import ModelError
            from ..geometry import GeometryError
            from ..solver import SolveError
            friendly = isinstance(e, (ModelError, GeometryError, SolveError))
            self.failed.emit(str(e) if friendly else f"Something went wrong: {e}",
                             "" if friendly else traceback.format_exc())
