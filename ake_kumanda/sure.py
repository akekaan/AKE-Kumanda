"""Zaman rölesi süresi: herhangi bir değer, saniye ya da dakika, virgül ya da nokta."""
from PyQt6.QtCore import QLocale, QTimer, pyqtSignal
from PyQt6.QtWidgets import QComboBox, QDoubleSpinBox, QHBoxLayout, QWidget


class _Spin(QDoubleSpinBox):
    def validate(self, text, pos):
        return super().validate(text.replace(",", "."), pos)

    def valueFromText(self, text):
        return super().valueFromText(text.replace(",", "."))

    def textFromValue(self, value):
        return f"{round(value, 2):g}"

    def focusInEvent(self, event):
        super().focusInEvent(event)
        QTimer.singleShot(0, self.selectAll)   # yazınca eski değerin yerine geçsin


class TimeInput(QWidget):
    """Değer her zaman saniye olarak okunur (seconds)."""
    edited = pyqtSignal()

    def __init__(self, seconds):
        super().__init__()
        row = QHBoxLayout(self)
        row.setContentsMargins(0, 0, 0, 0)
        self.spin, self.unit = _Spin(), QComboBox()
        self.spin.setLocale(QLocale(QLocale.Language.English))
        self.spin.setDecimals(2)
        self.spin.setKeyboardTracking(False)
        self.unit.addItem("sn", 1)
        self.unit.addItem("dk", 60)
        row.addWidget(self.spin, 1)
        row.addWidget(self.unit)
        self.setSeconds(seconds)
        self.spin.editingFinished.connect(self.edited.emit)
        self.unit.activated.connect(self._unit_changed)

    def _range(self):
        factor = self.unit.currentData()
        self.spin.setRange(0.1 if factor == 1 else 0.01, 3600 / factor)

    def setSeconds(self, seconds):
        minutes = seconds >= 60 and seconds % 60 == 0
        self.unit.setCurrentIndex(1 if minutes else 0)
        self._range()
        self.spin.setValue(seconds / self.unit.currentData())

    def seconds(self):
        return round(self.spin.value() * self.unit.currentData(), 3)

    def _unit_changed(self, _index):
        self._range()       # sayı aynı kalır: 8 sn -> 8 dk
        self.edited.emit()
