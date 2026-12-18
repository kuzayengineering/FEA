"""Checking for new versions, and asking before downloading and installing them."""
import time

from PySide6.QtCore import QThread, Signal, Qt, QUrl, QTimer
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QVBoxLayout, QLabel, QTextBrowser, QDialogButtonBox,
                               QPushButton, QProgressDialog, QMessageBox, QCheckBox)

from .. import __version__
from .. import updates

CHECK_EVERY_HOURS = 20


class _CheckThread(QThread):
    done = Signal(object, bool, str)        # release, newer, error message

    def run(self):
        try:
            rel, newer = updates.check()
            self.done.emit(rel, newer, "")
        except Exception as e:
            self.done.emit(None, False, str(e))


class _DownloadThread(QThread):
    progress = Signal(int, int)
    done = Signal(str, str)                 # new app folder, error message

    def __init__(self, rel, parent=None):
        super().__init__(parent)
        self.rel = rel
        self._cancel = False

    def cancel(self):
        self._cancel = True

    def run(self):
        try:
            folder = updates.download(self.rel, progress=lambda d, t: self.progress.emit(d, t),
                                      cancel=lambda: self._cancel)
            self.done.emit(folder, "")
        except updates.Cancelled:
            self.done.emit("", "cancelled")
        except Exception as e:
            self.done.emit("", str(e))


class UpdateAvailableDialog(QDialog):
    """Version X is available: Download and install / Later / Skip this version."""
    DOWNLOAD, LATER, SKIP = 1, 2, 3

    def __init__(self, parent, rel, packaged, auto_on):
        super().__init__(parent)
        self.setWindowTitle("Update available")
        self.resize(560, 460)
        self.choice = self.LATER
        v = QVBoxLayout(self)
        t = QLabel(f"<h3>Version {rel.version} is available</h3>"
                   f"You have version {__version__}.")
        v.addWidget(t)
        notes = QTextBrowser()
        notes.setOpenExternalLinks(True)
        notes.setMarkdown("### What's new\n\n" + (rel.notes.strip() or "(no notes)"))
        v.addWidget(notes, 1)
        if packaged:
            size = f" ({rel.asset_size / 1e6:,.0f} MB)" if rel.asset_size else ""
            msg = (f"Download it now{size}? You'll be asked again before anything is "
                   "installed.")
        else:
            msg = ("You're running the app from its Python source folder, which can't update "
                   "itself. Open the download page to get the new version.")
        lab = QLabel(msg)
        lab.setWordWrap(True)
        v.addWidget(lab)
        self.auto = QCheckBox("Check for updates automatically when the app starts")
        self.auto.setChecked(auto_on)
        v.addWidget(self.auto)
        bb = QDialogButtonBox()
        if packaged and rel.asset_url:
            b = bb.addButton("Download", QDialogButtonBox.AcceptRole)
            b.clicked.connect(lambda: self._pick(self.DOWNLOAD))
        else:
            b = bb.addButton("Open download page", QDialogButtonBox.AcceptRole)
            b.clicked.connect(lambda: (QDesktopServices.openUrl(QUrl(rel.page_url)),
                                       self._pick(self.LATER)))
        b.setDefault(True)
        bb.addButton("Later", QDialogButtonBox.RejectRole).clicked.connect(
            lambda: self._pick(self.LATER))
        bb.addButton("Skip this version", QDialogButtonBox.DestructiveRole).clicked.connect(
            lambda: self._pick(self.SKIP))
        v.addWidget(bb)

    def _pick(self, c):
        self.choice = c
        self.accept()


class Updater:
    """Owned by the main window. Checks quietly at start-up (at most about once a day)
    and on request from Help > Check for updates."""

    def __init__(self, mw):
        self.mw = mw
        self.s = mw.settings
        self._thread = None
        self._dl = None
        updates.clean_old_downloads()

    # settings -------------------------------------------------------------
    @property
    def auto_on(self):
        return str(self.s.value("updates/auto", "true")).lower() == "true"

    def set_auto(self, on):
        self.s.setValue("updates/auto", "true" if on else "false")

    # checking -------------------------------------------------------------
    def startup_check(self):
        if not self.auto_on:
            return
        last = float(self.s.value("updates/last_check", 0) or 0)
        if time.time() - last < CHECK_EVERY_HOURS * 3600:
            return
        QTimer.singleShot(4000, lambda: self.check(manual=False))

    def check(self, manual=True):
        if self._thread is not None and self._thread.isRunning():
            return
        if manual:
            self.mw.log("Checking for updates ...")
        self._thread = _CheckThread(self.mw)
        self._thread.done.connect(lambda r, n, e: self._checked(r, n, e, manual))
        self._thread.start()

    def _checked(self, rel, newer, err, manual):
        if err:
            if manual:
                QMessageBox.warning(self.mw, "Check for updates", err)
            else:
                self.mw.log(f"Update check skipped: {err}")
            return
        self.s.setValue("updates/last_check", time.time())
        if not newer:
            if manual:
                QMessageBox.information(self.mw, "Check for updates",
                                        f"You have the latest version ({__version__}).")
            return
        if not manual and self.s.value("updates/skip", "") == rel.version:
            self.mw.log(f"Version {rel.version} is available (you chose to skip it). "
                        "Help > Check for updates to get it.")
            return
        self.mw.log(f"Version {rel.version} is available.")
        d = UpdateAvailableDialog(self.mw, rel, updates.is_packaged(), self.auto_on)
        d.exec()
        self.set_auto(d.auto.isChecked())
        self.mw.update_auto_check_action()
        if d.choice == d.SKIP:
            self.s.setValue("updates/skip", rel.version)
        elif d.choice == d.DOWNLOAD:
            self._download(rel)

    # downloading ----------------------------------------------------------
    def _download(self, rel):
        pd = QProgressDialog(f"Downloading version {rel.version} ...", "Cancel", 0, 100, self.mw)
        pd.setWindowTitle("Downloading update")
        pd.setWindowModality(Qt.WindowModal)
        pd.setMinimumDuration(0)
        pd.setValue(0)
        t = _DownloadThread(rel, self.mw)
        self._dl = t

        def prog(done, total):
            if total:
                pd.setMaximum(100)
                pd.setValue(int(100 * done / total))
                pd.setLabelText(f"Downloading version {rel.version} ... "
                                f"{done / 1e6:,.0f} of {total / 1e6:,.0f} MB")
            else:
                pd.setMaximum(0)

        t.progress.connect(prog)
        pd.canceled.connect(t.cancel)
        t.done.connect(lambda folder, err: self._downloaded(rel, folder, err, pd))
        t.start()

    def _downloaded(self, rel, folder, err, pd):
        pd.close()
        if err == "cancelled":
            self.mw.log("Update download cancelled.")
            return
        if err:
            QMessageBox.warning(self.mw, "Update", err)
            return
        self.mw.log(f"Version {rel.version} downloaded and checked.")
        self._ask_install(rel, folder)

    # installing -----------------------------------------------------------
    def _ask_install(self, rel, folder):
        box = QMessageBox(self.mw)
        box.setWindowTitle("Install update")
        box.setIcon(QMessageBox.Question)
        box.setText(f"Version {rel.version} is downloaded and ready.")
        box.setInformativeText("Install it now? The app will close, update itself and start "
                               "again (about a minute). Your studies and settings are kept.")
        now = box.addButton("Install and restart", QMessageBox.AcceptRole)
        box.addButton("Not now", QMessageBox.RejectRole)
        box.exec()
        if box.clickedButton() is not now:
            self.mw.log("Update not installed. Help > Check for updates to install it later.")
            return
        if not self.mw.maybe_save():
            return
        try:
            updates.start_install(folder)
        except Exception as e:
            QMessageBox.warning(self.mw, "Install update", str(e))
            return
        self.mw.dirty = False          # already saved or discarded above
        self.mw.log("Installing the update; the app will restart.")
        self.mw.close()
