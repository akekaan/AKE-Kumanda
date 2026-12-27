"""AKE Kumanda - yan paneller: kütüphane, özellikler, zaman diyagramı."""
import json
from pathlib import Path

from PyQt6.QtWidgets import (QWidget, QVBoxLayout, QHBoxLayout, QLineEdit, QTreeWidget, QTreeWidgetItem,
                             QAbstractItemView, QFormLayout, QLabel, QComboBox, QDoubleSpinBox, QSpinBox,
                             QMenu, QPushButton, QScrollArea)
from PyQt6.QtGui import QPainter, QColor, QPen, QPixmap, QIcon, QBrush
from PyQt6.QtCore import Qt, QMimeData, QSize, QRectF, QPointF, QLocale

from .catalog import SPECS, CATS, WIRES, OPERATORS, LOADS1, PROTECT1, PROTECT3, CONTACTS, FAULT_LABELS
from . import i18n
from .items import SymbolItem, font

BLOCKS_PATH = Path.home() / ".ake_kumanda" / "blocks.json"


def load_blocks():
    try:
        return json.loads(BLOCKS_PATH.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return {}


def save_blocks(blocks):
    BLOCKS_PATH.parent.mkdir(parents=True, exist_ok=True)
    BLOCKS_PATH.write_text(json.dumps(blocks, ensure_ascii=False, indent=1), encoding="utf-8")


def make_icon(type):
    """Katalog simgesi: öğeyi gerçekten çizdirerek üretir (ayrı çizim kodu gerekmez)."""
    pm = QPixmap(48, 48)
    pm.fill(Qt.GlobalColor.transparent)
    p = QPainter(pm)
    sp = SPECS[type]
    scale = min(44 / max(sp.w, 60), 44 / max(sp.h, 60)) if type not in WIRES else 0.7
    p.scale(scale, scale)
    p.translate(2, 2)
    it = SymbolItem(type, "")
    it.setSelected(False)
    it.paint(p, None)
    p.end()
    return QIcon(pm)


from .sure import TimeInput

class LibraryTree(QTreeWidget):
    def mimeData(self, items):
        md = QMimeData()
        if items:
            v = items[0].data(0, Qt.ItemDataRole.UserRole)
            if v:
                md.setText(v)
        return md


class LibraryPanel(QWidget):
    def __init__(self, on_add, on_block, on_delete_block):
        super().__init__()
        self.on_add, self.on_block, self.on_delete_block = on_add, on_block, on_delete_block
        lay = QVBoxLayout(self)
        lay.setContentsMargins(4, 4, 4, 4)
        self.search = QLineEdit()
        self.search.setPlaceholderText(i18n.tr("Ara..."))
        self.search.setClearButtonEnabled(True)
        self.search.textChanged.connect(self.apply_filter)
        lay.addWidget(self.search)
        self.tree = LibraryTree()
        self.tree.setHeaderHidden(True)
        self.tree.setIconSize(QSize(40, 40))
        self.tree.setDragEnabled(True)
        self.tree.setDragDropMode(QAbstractItemView.DragDropMode.DragOnly)
        self.tree.itemClicked.connect(self._clicked)
        self.tree.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self.tree.customContextMenuRequested.connect(self._menu)
        lay.addWidget(self.tree)
        self.rebuild()

    def rebuild(self):
        self.tree.clear()
        lang = i18n.LANG
        for ci, names in enumerate(CATS):
            top = QTreeWidgetItem([names[0] if lang == "tr" else names[1]])
            for t, sp in SPECS.items():
                if sp.cat == ci:
                    it = QTreeWidgetItem([sp.tr if lang == "tr" else sp.en])
                    it.setIcon(0, make_icon(t))
                    it.setData(0, Qt.ItemDataRole.UserRole, "AKE:" + t)
                    top.addChild(it)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        blocks = load_blocks()
        if blocks:
            top = QTreeWidgetItem([i18n.tr("Kullanıcı Blokları")])
            for name in sorted(blocks):
                it = QTreeWidgetItem([name])
                it.setData(0, Qt.ItemDataRole.UserRole, "BLK:" + name)
                top.addChild(it)
            self.tree.addTopLevelItem(top)
            top.setExpanded(True)
        self.apply_filter(self.search.text())

    def apply_filter(self, text):
        text = text.strip().lower()
        for i in range(self.tree.topLevelItemCount()):
            top = self.tree.topLevelItem(i)
            vis = 0
            for j in range(top.childCount()):
                ch = top.child(j)
                hide = bool(text) and text not in ch.text(0).lower()
                ch.setHidden(hide)
                vis += not hide
            top.setHidden(vis == 0)
            if text and vis:
                top.setExpanded(True)

    def _clicked(self, item, _col):
        v = item.data(0, Qt.ItemDataRole.UserRole)
        if not v:
            return
        (self.on_add if v.startswith("AKE:") else self.on_block)(v[4:])

    def _menu(self, pos):
        item = self.tree.itemAt(pos)
        v = item.data(0, Qt.ItemDataRole.UserRole) if item else None
        if v and v.startswith("BLK:"):
            m = QMenu()
            act = m.addAction("Bloğu sil")
            if m.exec(self.tree.viewport().mapToGlobal(pos)) == act:
                self.on_delete_block(v[4:])


class PropertiesPanel(QWidget):
    """Seçili bileşenin özelliklerini düzenler.

    Önemli: Bir alan düzenlenince form yeniden KURULMAZ (sinyali gönderen bileşeni silmek hem değerin
    sıfırlanmasına hem de çökmeye yol açabiliyordu). Aynı bileşen seçiliyken değerler yerinde yenilenir.
    """

    def __init__(self, main):
        super().__init__()
        self.main, self.items, self._fields, self._sig = main, [], {}, None
        outer = QVBoxLayout(self)
        outer.setContentsMargins(6, 6, 6, 6)
        self.title = QLabel()
        self.title.setWordWrap(True)
        outer.addWidget(self.title)
        self.form = QFormLayout()
        outer.addLayout(self.form)
        outer.addStretch(1)
        self.set_items([])

    def _clear(self):
        self._fields = {}
        while self.form.rowCount():
            self.form.removeRow(0)

    def set_items(self, items):
        single = len(items) == 1
        sig = (id(items[0]), items[0].type, bool(self.main.simulation_running)) if single else (len(items),)
        if single and len(self.items) == 1 and self.items[0] is items[0] and sig == self._sig:
            self._refresh()
            return
        self._sig = sig
        self._clear()
        self.items = list(items)
        if not items:
            self.title.setText("Bileşen seçilmedi.\nÇift tık: etiket / zaman ayarı / kablo bağlama. R: döndür.")
            return
        if len(items) > 1:
            self.title.setText(f"{len(items)} bileşen seçili")
            return
        it = items[0]
        sp, t = it.spec, it.type
        self.title.setText(f"<b>{sp.tr if i18n.LANG == 'tr' else sp.en}</b>")
        if t in WIRES:
            self._spin("length", "Uzunluk (px)", 20, 3000, 20, 0, integer=True)
            return
        if t == "NODE":
            return
        self._line("tag", "Etiket")
        if sp.rot:
            self._combo("rot", "Döndürme", [("0°", 0), ("90°", 1), ("180°", 2), ("270°", 3)])
        if t == "TIMER":
            self._combo("timer_mode", "Tür", [("TON (çekmede gecikmeli)", "TON"), ("TOF (düşmede gecikmeli)", "TOF")])
            w = TimeInput(float(self.items[0].timer_value))
            w.edited.connect(lambda w=w: self._apply("timer_value", w.seconds()))
            self._fields["timer_value"] = (w, "time")
            self.form.addRow("Süre", w)
        if t == "COUNTER":
            self._spin("preset", "Ön ayar (sayı)", 1, 9999, 1, 0, integer=True)
        if t in LOADS1 or t == "MOTOR3":
            self._spin("v_rated", "Anma gerilimi (V)", 1, 1000, 1, 0)
            self._spin("power", "Güç (W)", 0.1, 100000, 1, 1)
        if t in PROTECT1 or t in PROTECT3:
            self._spin("rating", "Anma / ayar akımı (A)", 0.1, 1000, 0.5, 1)
        if t == "MOTOR3":
            self._combo("conn", "Klemens bağlantısı", [("Üçgen (köprülü)", "delta"), ("Yıldız (köprülü)", "star"),
                                                       ("Açık (6 uç)", "open")])
        if self.main.simulation_running or it.fault:
            lab = FAULT_LABELS.get(it.fault, ("Yok", "None"))[0 if i18n.LANG == "tr" else 1] if it.fault else "Yok"
            self.form.addRow("Arıza", QLabel(lab if not it.hide_fault else "?"))

    def _refresh(self):
        it = self.items[0]
        for key, (w, kind) in self._fields.items():
            if w.hasFocus():
                continue
            v = getattr(it, key)
            w.blockSignals(True)
            if kind == "line":
                w.setText(str(v))
            elif kind == "ispin":
                w.setValue(int(v))
            elif kind == "time":
                w.setSeconds(float(v))
            elif kind == "dspin":
                w.setValue(float(v))
            else:
                w.setCurrentIndex(max(0, w.findData(v)))
            w.blockSignals(False)

    def _apply(self, key, value):
        if len(self.items) != 1:
            return
        it = self.items[0]
        if isinstance(value, float):
            value = round(value, 3)
        new = it.get_props()
        new[key] = value
        self.main.commit_item_props(it, new, "Özellik değiştir")

    def _line(self, key, label):
        w = QLineEdit(str(getattr(self.items[0], key)))
        w.editingFinished.connect(lambda: self._apply(key, w.text().strip().upper().replace(" ", "")))
        self._fields[key] = (w, "line")
        self.form.addRow(label, w)

    def _spin(self, key, label, lo, hi, step, dec=0, integer=False):
        if integer:
            w = QSpinBox()
            w.setRange(int(lo), int(hi))
            w.setSingleStep(int(step))
            w.setValue(int(getattr(self.items[0], key)))
        else:
            w = QDoubleSpinBox()
            w.setLocale(QLocale(QLocale.Language.English))     # ondalık ayırıcı her zaman nokta (6.5)
            w.setDecimals(dec)
            w.setRange(lo, hi)
            w.setSingleStep(step)
            w.setValue(float(getattr(self.items[0], key)))
        w.setKeyboardTracking(False)
        w.editingFinished.connect(lambda: self._apply(key, w.value()))
        self._fields[key] = (w, "ispin" if integer else "dspin")
        self.form.addRow(label, w)

    def _combo(self, key, label, options):
        w = QComboBox()
        for text, val in options:
            w.addItem(text, val)
        w.setCurrentIndex(max(0, w.findData(getattr(self.items[0], key))))
        w.activated.connect(lambda _i: self._apply(key, w.currentData()))
        self._fields[key] = (w, "combo")
        self.form.addRow(label, w)


class TimingDiagram(QWidget):
    """Mantık analizörü benzeri zaman diyagramı: etiket başına bir iz."""
    LANE, LABEL_W = 24, 70

    def __init__(self):
        super().__init__()
        self.hist, self.now, self.window = {}, 0.0, 30.0
        self.setMinimumHeight(140)

    def clear(self):
        self.hist, self.now = {}, 0.0
        self.update()

    def record(self, t, sig):
        self.now = t
        for tag, v in sig.items():
            h = self.hist.setdefault(tag, [])
            if not h or h[-1][1] != v:
                h.append((t, v))
        self.setMinimumHeight(max(140, 30 + self.LANE * len(self.hist)))
        self.update()

    def set_window(self, sec):
        self.window = float(sec)
        self.update()

    def paintEvent(self, e):
        p = QPainter(self)
        pal = self.palette()
        p.fillRect(self.rect(), pal.base())
        fg = pal.text().color()
        w, x0 = self.width(), self.LABEL_W
        t1 = max(self.now, self.window)
        t0 = t1 - self.window
        sx = (w - x0 - 8) / self.window
        p.setFont(font(10))
        step = 5 if self.window <= 60 else 10
        k = int(t0 // step) * step
        while k <= t1:
            if k >= t0:
                x = x0 + (k - t0) * sx
                p.setPen(QPen(QColor(128, 128, 128, 90), 1, Qt.PenStyle.DotLine))
                p.drawLine(int(x), 18, int(x), self.height())
                p.setPen(fg)
                p.drawText(QPointF(x + 2, 12), f"{k:g}s")
            k += step
        colors = ["#e74c3c", "#27ae60", "#2980b9", "#f39c12", "#8e44ad", "#16a085", "#d35400", "#7f8c8d"]
        for i, tag in enumerate(sorted(self.hist)):
            y = 24 + i * self.LANE
            h = self.hist[tag]
            p.setPen(fg)
            p.setFont(font(11, True))
            p.drawText(QRectF(2, y, x0 - 6, self.LANE - 4), Qt.AlignmentFlag.AlignVCenter | Qt.AlignmentFlag.AlignRight,
                       tag)
            hi, lo = y + 3, y + self.LANE - 7
            p.setPen(QPen(QColor(colors[i % len(colors)]), 2))
            prev_t, prev_v = t0, False
            for tt, v in h:
                if tt <= t0:
                    prev_v = v
            pts = [(t0, prev_v)]
            for tt, v in h:
                if tt > t0:
                    pts.append((tt, v))
            pts.append((t1, pts[-1][1]))
            for j in range(len(pts) - 1):
                (ta, va), (tb, vb) = pts[j], pts[j + 1]
                xa, xb = x0 + (ta - t0) * sx, x0 + (tb - t0) * sx
                ya = hi if va else lo
                p.drawLine(QPointF(xa, ya), QPointF(xb, ya))
                if vb != va and tb < t1:
                    p.drawLine(QPointF(xb, hi), QPointF(xb, lo))
