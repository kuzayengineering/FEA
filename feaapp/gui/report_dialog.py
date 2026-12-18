import os

from PySide6.QtCore import Qt, QUrl
from PySide6.QtGui import QDesktopServices
from PySide6.QtWidgets import (QDialog, QFormLayout, QLineEdit, QTextEdit, QDialogButtonBox,
                               QFileDialog, QMessageBox, QApplication, QVBoxLayout, QCheckBox)


class ReportDialog(QDialog):
    def __init__(self, mw):
        super().__init__(mw)
        self.mw = mw
        self.setWindowTitle("PDF report")
        self.resize(560, 380)
        v = QVBoxLayout(self)
        f = QFormLayout()
        s = mw.settings
        self.title = QLineEdit(mw.study.title)
        self.project = QLineEdit(s.value("report/project", ""))
        self.by = QLineEdit(s.value("report/by", ""))
        self.notes = QTextEdit(mw.study.notes)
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
        mw = self.mw
        path, _ = QFileDialog.getSaveFileName(self, "Save report", mw._default_name(".pdf"),
                                              "PDF (*.pdf)")
        if not path:
            return
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        mw.settings.setValue("report/project", self.project.text())
        mw.settings.setValue("report/by", self.by.text())
        mw.study.title = self.title.text() or mw.study.title
        mw.study.notes = self.notes.toPlainText()
        from ..report import make_report
        QApplication.setOverrideCursor(Qt.WaitCursor)
        try:
            make_report(mw.study, mw.geom, path, self.title.text(), self.project.text(),
                        self.by.text(), self.notes.toPlainText(), log=mw.log)
        except PermissionError:
            QMessageBox.warning(self, "PDF report", "Could not write the file. Is it open in "
                                                    "another program?")
            return
        except Exception as e:
            import traceback
            mw.log(traceback.format_exc())
            QMessageBox.warning(self, "PDF report", f"Could not make the report:\n{e}")
            return
        finally:
            QApplication.restoreOverrideCursor()
        mw.log(f"Report saved: {path}")
        if self.open_after.isChecked():
            QDesktopServices.openUrl(QUrl.fromLocalFile(os.path.abspath(path)))
        self.accept()
