from PySide6.QtWidgets import QDialog, QVBoxLayout, QDialogButtonBox


class CurveDialog(QDialog):
    def __init__(self, parent, study):
        super().__init__(parent)
        from matplotlib.backends.backend_qtagg import FigureCanvasQTAgg
        from ..charts import curve_figure
        self.setWindowTitle("Load-deflection curve")
        self.resize(820, 560)
        v = QVBoxLayout(self)
        fig = curve_figure(study, study.results)
        v.addWidget(FigureCanvasQTAgg(fig))
        b = QDialogButtonBox(QDialogButtonBox.Close)
        b.rejected.connect(self.reject)
        v.addWidget(b)
