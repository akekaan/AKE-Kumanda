"""AKE Kumanda - ana pencere."""
import html
import json
import math
import os
import random
import sys
import threading
import time
import traceback
from pathlib import Path

from PyQt6.QtWidgets import (QApplication, QMainWindow, QTabWidget, QDockWidget, QTextEdit, QTableWidget,
                             QTableWidgetItem, QMessageBox, QFileDialog, QInputDialog, QToolBar, QLabel, QWidget,
                             QVBoxLayout, QHBoxLayout, QComboBox, QPushButton, QDialog, QDialogButtonBox,
                             QFormLayout, QLineEdit, QSpinBox, QGraphicsEllipseItem, QGraphicsSimpleTextItem,
                             QGraphicsItem)
from PyQt6.QtGui import (QAction, QActionGroup, QKeySequence, QUndoStack, QUndoCommand, QColor, QPalette,
                         QBrush, QPen, QIcon)
from PyQt6.QtCore import Qt, QTimer, QSettings, QPointF, QLocale, pyqtSignal

from . import __version__, i18n, theme, exporter, project as prj
from . import kablo
from .sure import TimeInput
from .alistirma import ArizaPaneli
from .gorev import GorevPaneli
from PyQt6.QtWidgets import QComboBox, QDialog, QDialogButtonBox, QFormLayout
from .catalog import (GRID, WIRES, CONTACTS, OPERATORS, PROTECT1, PROTECT3, LOADS1, SPECS, PROP_DEFAULTS,
                      fault_options, FAULT_LABELS)
from .engine import Simulator, Bar, Comp, HEAT
from .examples import EXAMPLES
from .items import SymbolItem, ItemsCommand, MoveCommand, PropCommand, BarsCommand, snap
from .canvas import WorkCanvas, MiniMap
from .panels import LibraryPanel, PropertiesPanel, TimingDiagram, load_blocks, save_blocks
from .theme import T

tr = i18n.tr
HOME = Path.home() / ".ake_kumanda"
AUTOSAVE = HOME / "autosave.ake"
ERRLOG = HOME / "hata.log"


def log_error(where, exc):
    """Hatayı ~/.ake_kumanda/hata.log dosyasına yazar (sorun bildirirken gönderilebilir)."""
    try:
        HOME.mkdir(parents=True, exist_ok=True)
        with open(ERRLOG, "a", encoding="utf-8") as f:
            f.write(f"\n[{time.strftime('%Y-%m-%d %H:%M:%S')}] {where}\n")
            f.write("".join(traceback.format_exception(type(exc), exc, exc.__traceback__)))
    except OSError:
        pass


def apply_app_theme(name):
    theme.set_theme(name)
    app = QApplication.instance()
    if name == "dark":
        pal = QPalette()
        for role, col in ((QPalette.ColorRole.Window, "#2d2d30"), (QPalette.ColorRole.WindowText, "#e6e6e6"),
                          (QPalette.ColorRole.Base, "#1e1f22"), (QPalette.ColorRole.AlternateBase, "#2d2d30"),
                          (QPalette.ColorRole.Text, "#e6e6e6"), (QPalette.ColorRole.Button, "#3c3f41"),
                          (QPalette.ColorRole.ButtonText, "#e6e6e6"), (QPalette.ColorRole.Highlight, "#2a82da"),
                          (QPalette.ColorRole.HighlightedText, "#ffffff"), (QPalette.ColorRole.ToolTipBase, "#3c3f41"),
                          (QPalette.ColorRole.ToolTipText, "#e6e6e6")):
            pal.setColor(role, QColor(col))
        app.setPalette(pal)
    else:
        app.setPalette(app.style().standardPalette())


class MainWindow(QMainWindow):

    def __init__(self):
        super().__init__()
        self.settings = QSettings("AKE", "Kumanda")
        i18n.set_lang(self.settings.value("lang", "tr"))
        self.theme_name = self.settings.value("theme", "light")
        apply_app_theme(self.theme_name)
        self.flow_on = self.settings.value("flow", "true") in (True, "true")
        SymbolItem.show_terms = self.settings.value("terms", "false") in (True, "true")

        self._closing = False
        self.undo_stack = QUndoStack(self)
        self.meta, self.current_file = prj.new_meta(), None
        self.simulation_running, self.paused, self.fault_shown = False, False, False
        self.tool, self.time_scale, self.flow_phase = "select", 1.0, 0.0
        self.sim, self.cid_map, self.sim_faults, self._last = None, {}, {}, 0.0
        self.clipboard, self.paste_count = [], 0
        self.meter, self.meter_items, self.meter_scene, self.meter_text = [], [], None, None
        self._table_key = None
        self.props = None

        self.sim_timer = QTimer(self)
        self.sim_timer.setInterval(50)
        self.sim_timer.timeout.connect(self.on_tick)

        self.tabs = QTabWidget()
        self.tabs.setMovable(True)
        self.tabs.currentChanged.connect(self.on_tab_changed)
        self.tabs.tabBarDoubleClicked.connect(lambda _i: self.rename_page())
        self.setCentralWidget(self.tabs)

        self._build_docks()
        self._build_menus()
        self._build_toolbar()
        self.status_label = QLabel()
        self.statusBar().addPermanentWidget(self.status_label)
        self.undo_stack.indexChanged.connect(lambda _i: self._on_stack_changed())
        self.undo_stack.cleanChanged.connect(lambda _c: self._on_stack_changed(title_only=True))
        QApplication.instance().aboutToQuit.connect(self._shutdown)

        self.add_page(prj.new_page())
        self.undo_stack.setClean()
        self.set_status("Düzenleme modu", "#7f8c8d")
        self.update_title()
        self.log("AKE Kumanda hazır. Kütüphaneden bileşen sürükleyin; W: kablo çiz, R: döndür, F5: simülasyon.", "ok")
        geo = self.settings.value("geometry")
        if geo:
            self.restoreGeometry(geo)
        else:
            self.resize(1500, 900)
        st = self.settings.value("state")
        if st:
            self.restoreState(st)
        self.autosave_timer = QTimer(self)
        self.autosave_timer.timeout.connect(self.autosave)
        self.autosave_timer.start(60000)
        QTimer.singleShot(400, self.check_recovery)

    # ==================================================================== kurulum
    def _dock(self, title, widget, area, name):
        d = QDockWidget(tr(title), self)
        d.setObjectName(name)
        d.setWidget(widget)
        self.addDockWidget(area, d)
        return d

    def _build_docks(self):
        left, right, bottom = (Qt.DockWidgetArea.LeftDockWidgetArea, Qt.DockWidgetArea.RightDockWidgetArea,
                               Qt.DockWidgetArea.BottomDockWidgetArea)
        self.library = LibraryPanel(self.add_component, self.add_block, self.delete_block)
        self.d_lib = self._dock("Bileşen Kütüphanesi", self.library, left, "lib")
        self.props = PropertiesPanel(self)
        self.d_props = self._dock("Özellikler", self.props, right, "props")
        self.table = QTableWidget(0, 4)
        self.table.setHorizontalHeaderLabels(["Etiket", "Tür", "Durum", "V / A"])
        self.table.setEditTriggers(QTableWidget.EditTrigger.NoEditTriggers)
        self.table.horizontalHeader().setStretchLastSection(True)
        self.table.verticalHeader().setVisible(False)
        self.d_table = self._dock("Sinyal Tablosu", self.table, right, "table")
        self.minimap = MiniMap(self)
        self.d_map = self._dock("Mini Harita", self.minimap, right, "map")
        self.timing = TimingDiagram()
        box = QWidget()
        lay = QVBoxLayout(box)
        lay.setContentsMargins(2, 2, 2, 2)
        head = QHBoxLayout()
        self.win_combo = QComboBox()
        for s in (10, 30, 60, 120):
            self.win_combo.addItem(f"{s} s", s)
        self.win_combo.setCurrentIndex(1)
        self.win_combo.activated.connect(lambda _i: self.timing.set_window(self.win_combo.currentData()))
        clr = QPushButton("Temizle")
        clr.clicked.connect(self.timing.clear)
        head.addWidget(QLabel("Pencere:"))
        head.addWidget(self.win_combo)
        head.addWidget(clr)
        head.addStretch(1)
        lay.addLayout(head)
        from PyQt6.QtWidgets import QScrollArea
        sa = QScrollArea()
        sa.setWidgetResizable(True)
        sa.setWidget(self.timing)
        lay.addWidget(sa)
        self.d_timing = self._dock("Zaman Diyagramı", box, bottom, "timing")
        self.log_box = QTextEdit()
        self.log_box.setReadOnly(True)
        self.d_log = self._dock("Bildirimler", self.log_box, bottom, "log")
        self.tabifyDockWidget(self.d_props, self.d_map)
        self.tabifyDockWidget(self.d_table, self.d_props)
        self.d_props.raise_()
        self.tabifyDockWidget(self.d_log, self.d_timing)
        self.d_log.raise_()

    def _act(self, menu, text, slot, shortcut=None):
        a = QAction(tr(text), self)
        if shortcut:
            a.setShortcut(QKeySequence(shortcut))
        a.triggered.connect(lambda _c=False: slot())
        menu.addAction(a)
        return a

    def _toggle(self, menu, text, slot, state):
        a = QAction(tr(text), self)
        a.setCheckable(True)
        a.setChecked(state)
        a.toggled.connect(slot)
        menu.addAction(a)
        return a

    def _build_menus(self):
        mb = self.menuBar()
        fm = mb.addMenu(tr("Dosya"))
        self._act(fm, "Yeni", self.new_project, "Ctrl+N")
        self._act(fm, "Aç...", self.open_project, "Ctrl+O")
        self.recent_menu = fm.addMenu(tr("Son Açılanlar"))
        self.rebuild_recent()
        self._act(fm, "Kaydet", lambda: self.save_project(), "Ctrl+S")
        self._act(fm, "Farklı Kaydet...", lambda: self.save_project(True), "Ctrl+Shift+S")
        fm.addSeparator()
        ex = fm.addMenu(tr("Dışa Aktar"))
        self._act(ex, "PDF Şema...", lambda: self.export_sheet("pdf"))
        self._act(ex, "SVG Şema...", lambda: self.export_sheet("svg"))
        self._act(ex, "PNG Görüntü...", self.export_png)
        ex.addSeparator()
        self._act(ex, "Malzeme Listesi (BOM)...", self.export_bom)
        self._act(ex, "Bağlantı Listesi...", self.export_netlist)
        self._act(ex, "Montaj Listesi (kablo numaralı)...", self.export_wiring)
        self._act(fm, "Antet Bilgileri...", self.edit_meta)
        fm.addSeparator()
        self._act(fm, "Çıkış", self.close, "Ctrl+Q")

        em = mb.addMenu(tr("Düzenle"))
        self.act_undo = self.undo_stack.createUndoAction(self, tr("Geri Al"))
        self.act_undo.setShortcut(QKeySequence("Ctrl+Z"))
        self.act_redo = self.undo_stack.createRedoAction(self, tr("Yinele"))
        self.act_redo.setShortcuts([QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        em.addAction(self.act_undo)
        em.addAction(self.act_redo)
        em.addSeparator()
        self.edit_actions = [self.act_undo, self.act_redo]
        A = self.edit_actions.append
        A(self._act(em, "Kopyala", self.copy_selection, "Ctrl+C"))
        A(self._act(em, "Yapıştır", self.paste, "Ctrl+V"))
        A(self._act(em, "Çoğalt", lambda: self.duplicate_items(self.selected_items()), "Ctrl+D"))
        a = self._act(em, "Sil", lambda: self.delete_items(self.selected_items()))
        a.setShortcuts([QKeySequence("Delete"), QKeySequence("Backspace")])
        A(a)
        A(self._act(em, "Tümünü Seç", self.select_all, "Ctrl+A"))
        A(self._act(em, "Döndür", self.rotate_selected, "R"))
        al = em.addMenu(tr("Hizala"))
        for text, mode in (("Sola", "left"), ("Sağa", "right"), ("Üste", "top"), ("Alta", "bottom"),
                           ("Yatay Ortala", "hc"), ("Dikey Ortala", "vc"), ("Yatay Eşit Dağıt", "dh"),
                           ("Dikey Eşit Dağıt", "dv")):
            A(self._act(al, text, lambda m=mode: self.align(m)))
        A(self._act(em, "Seçimi Kütüphaneye Ekle...", self.save_selection_block))

        vm = mb.addMenu(tr("Görünüm"))
        self.wire_timer = QTimer(self)
        self.wire_timer.timeout.connect(self.refresh_wiring)
        self.wire_action = vm.addAction("Kablo Numaraları")
        self.wire_action.setCheckable(True)
        self.wire_action.setShortcut("Ctrl+K")
        self.wire_action.toggled.connect(self.toggle_wiring)
        self._act(vm, "Yakınlaştır", lambda: self.canvas.zoom(1.15), "Ctrl++")
        self._act(vm, "Uzaklaştır", lambda: self.canvas.zoom(1 / 1.15), "Ctrl+-")
        self._act(vm, "Sığdır", lambda: self.canvas.fit(), "Ctrl+9")
        self._act(vm, "Yakınlaştırmayı Sıfırla", lambda: self.canvas.resetTransform(), "Ctrl+0")
        vm.addSeparator()
        self._toggle(vm, "Koyu Tema", self.set_dark, self.theme_name == "dark")
        self._toggle(vm, "Terminal Numaralarını Göster", self.set_terms, SymbolItem.show_terms)
        self._toggle(vm, "Akım Animasyonu", self.set_flow, self.flow_on)
        lm = vm.addMenu(tr("Dil"))
        self._act(lm, "Türkçe", lambda: self.set_language("tr"))
        self._act(lm, "English", lambda: self.set_language("en"))
        vm.addSeparator()
        for d in (self.d_lib, self.d_props, self.d_table, self.d_map, self.d_timing, self.d_log):
            vm.addAction(d.toggleViewAction())

        cm = mb.addMenu(tr("Devre"))
        A(self._act(cm, "Besleme / Bara Ayarları...", self.edit_bars))
        A(self._act(cm, "Seçili Kabloyu Otomatik Bağla", self.auto_connect_selected, "Ctrl+L"))
        cm.addSeparator()
        A(self._act(cm, "Yeni Sayfa", self.new_page_action, "Ctrl+Shift+N"))
        A(self._act(cm, "Sayfayı Yeniden Adlandır...", self.rename_page))
        A(self._act(cm, "Sayfayı Sil", self.delete_page))
        cm.addSeparator()
        self._act(cm, "Devreyi Doğrula", self.run_validation, "Ctrl+T")

        sm = mb.addMenu(tr("Simülasyon"))
        self.act_start = self._act(sm, "Başlat", self.start_simulation, "F5")
        self.act_pause = self._act(sm, "Duraklat / Devam", self.toggle_pause, "F7")
        self.act_step = self._act(sm, "Adım İlerle", self.step_once, "F10")
        self.act_stop = self._act(sm, "Durdur", self.stop_simulation, "F6")
        for a in (self.act_pause, self.act_step, self.act_stop):
            a.setEnabled(False)
        sm.addSeparator()
        sp = sm.addMenu(tr("Zaman Ölçeği"))
        grp = QActionGroup(self)
        for s in (1, 2, 5, 10, 20):
            a = QAction(f"×{s}", self, checkable=True)
            a.setChecked(s == 1)
            a.triggered.connect(lambda _c=False, v=s: self.set_time_scale(v))
            grp.addAction(a)
            sp.addAction(a)
        sm.addSeparator()
        self._act(sm, "Rastgele Gizli Arıza Ekle", self.random_fault)
        self._act(sm, "Gizli Arızaları Göster", self.reveal_faults)
        self._act(sm, "Tüm Arızaları Temizle", self.clear_faults)
        self._act(sm, "Arıza Bulma Alıştırması...", self.open_fault_practice)
        self._act(sm, "Görev / Sınav Modu...", self.open_tasks)

        tm = mb.addMenu(tr("Araçlar"))
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for text, name, key in (("Seç", "select", "V"), ("Kablo Çiz", "wire", "W"), ("Multimetre", "meter", "M")):
            a = QAction(tr(text), self, checkable=True)
            a.setShortcut(QKeySequence(key))
            a.setChecked(name == "select")
            a.triggered.connect(lambda _c=False, n=name: self.set_tool(n))
            self.tool_group.addAction(a)
            tm.addAction(a)
            self.tool_actions[name] = a

        xm = mb.addMenu(tr("Örnek Devreler"))
        for i, (trn, en, _f) in enumerate(EXAMPLES):
            self._act(xm, trn if i18n.LANG == "tr" else en, lambda k=i: self.load_example(k))

        hm = mb.addMenu(tr("Yardım"))
        self._act(hm, "Kullanım Kılavuzu", self.show_help, "F1")
        self._act(hm, "Hakkında", lambda: QMessageBox.about(
            self, "AKE Kumanda", f"AKE Kumanda v{__version__}\nOtomatik kumanda ve güç devresi simülatörü."))

    def _build_toolbar(self):
        tb = QToolBar("Araçlar")
        tb.setObjectName("toolbar")
        self.addToolBar(tb)
        for name in ("select", "wire", "meter"):
            tb.addAction(self.tool_actions[name])
        tb.addSeparator()
        self.btn_play = QPushButton("▶ " + tr("SİMÜLASYON"))
        self.btn_play.setStyleSheet("background:#2ecc71;color:white;font-weight:bold;padding:5px 10px;")
        self.btn_play.clicked.connect(self.start_simulation)
        tb.addWidget(self.btn_play)
        self.btn_pause = QPushButton("⏸")
        self.btn_pause.setEnabled(False)
        self.btn_pause.clicked.connect(self.toggle_pause)
        tb.addWidget(self.btn_pause)
        self.btn_step = QPushButton("⏭")
        self.btn_step.setEnabled(False)
        self.btn_step.clicked.connect(self.step_once)
        tb.addWidget(self.btn_step)
        self.btn_stop = QPushButton("⏹")
        self.btn_stop.setStyleSheet("background:#e74c3c;color:white;font-weight:bold;padding:5px 10px;")
        self.btn_stop.setEnabled(False)
        self.btn_stop.clicked.connect(self.stop_simulation)
        tb.addWidget(self.btn_stop)

    # ==================================================================== yardımcılar
    @property
    def canvas(self):
        return self.tabs.currentWidget()

    @property
    def scene(self):
        c = self.canvas
        return c.scene_obj if c else None

    def canvases(self):
        return [self.tabs.widget(i) for i in range(self.tabs.count())]

    def all_scenes(self):
        return [c.scene_obj for c in self.canvases()]

    def all_items(self):
        return [i for sc in self.all_scenes() for i in sc.sym_items()]

    def selected_items(self):
        sc = self.scene
        return [i for i in sc.selectedItems() if isinstance(i, SymbolItem)] if sc else []

    def log(self, msg, level="info"):
        colors = {"info": T["fg"], "ok": "#27ae60", "warn": "#e67e22", "err": "#e74c3c"}
        self.log_box.append(f'<span style="color:{colors.get(level, T["fg"])}">[{time.strftime("%H:%M:%S")}] {msg}</span>')

    def set_status(self, text, color):
        self.status_label.setText(f"<b style='color:{color}'>{text}</b>")

    def update_title(self):
        name = os.path.basename(self.current_file) if self.current_file else "Adsız"
        star = "*" if not self.undo_stack.isClean() else ""
        self.setWindowTitle(f"{name}{star} - AKE Kumanda v{__version__}")

    def after_edit(self):
        for sc in self.all_scenes():
            sc.update_junctions()
        self.update_xrefs()
        self.on_selection()
        self.minimap.refit()
        self.minimap.viewport().update()
        self.update_title()

    def update_xrefs(self):
        counts = {}
        for it in self.all_items():
            if it.type in CONTACTS or it.type == "POWER_K":
                c = counts.setdefault(it.tag, [0, 0, 0])
                c[2 if it.type == "POWER_K" else (0 if it.type == "NO_CONTACT" else 1)] += 1
        for it in self.all_items():
            if it.type in ("COIL", "TIMER", "COUNTER", "THERMAL"):
                c = counts.get(it.tag, [0, 0, 0])
                it.xref = f"{c[0]}NO {c[1]}NC" + (f" +{c[2]}P" if c[2] else "")
                it.update()

    def on_selection(self):
        if self.props is None:
            return
        try:
            self.props.set_items(self.selected_items())
        except RuntimeError:
            pass

    def on_tab_changed(self, _i):
        sc = self.scene
        if sc is not None:
            self.minimap.attach(sc)
            self.on_selection()

    # ==================================================================== sayfalar
    def add_page(self, page):
        cv = WorkCanvas(self, page)
        sc = cv.scene_obj
        sc.flow_on = self.flow_on
        for d in page.get("items", []):
            sc.addItem(SymbolItem.from_dict(d))
        sc.selectionChanged.connect(self.on_selection)
        self.tabs.addTab(cv, page.get("name", "Sayfa"))
        self.tabs.setCurrentWidget(cv)
        sc.update_junctions()
        self.set_tool(self.tool, quiet=True)
        self.update_xrefs()
        return cv

    def _dirty(self):
        self.undo_stack.push(QUndoCommand("Sayfa işlemi"))

    def new_page_action(self):
        if self.simulation_running:
            return
        n = self.tabs.count() + 1
        cur = self.scene.cfg if self.scene else {"supply": "AC1"}
        sup = self.ask_supply(cur.get("supply", "AC1"))
        if sup is None:
            return
        page = prj.new_page(f"Sayfa {n}", sup, cur.get("width", 860), cur.get("height", 1000))
        self.add_page(page)
        self._dirty()

    def rename_page(self):
        if self.scene is None:
            return
        name, ok = QInputDialog.getText(self, "Sayfa Adı", "Yeni ad:", text=self.scene.cfg.get("name", ""))
        if ok and name.strip():
            self.scene.cfg["name"] = name.strip()
            self.tabs.setTabText(self.tabs.currentIndex(), name.strip())
            self._dirty()

    def delete_page(self):
        if self.simulation_running or self.tabs.count() < 2:
            self.log("En az bir sayfa kalmalı.", "warn")
            return
        if QMessageBox.question(self, "Sayfayı Sil", "Bu sayfa ve içindekiler silinsin mi? (Geri alınamaz)") \
                != QMessageBox.StandardButton.Yes:
            return
        self.undo_stack.clear()
        i = self.tabs.currentIndex()
        w = self.tabs.widget(i)
        self.tabs.removeTab(i)
        w.deleteLater()
        self._dirty()

    # ==================================================================== bileşen işlemleri
    def next_tag(self, prefix):
        import re
        nums = [int(m.group(1)) for it in self.all_items()
                for m in [re.fullmatch(re.escape(prefix) + r"(\d+)", it.tag)] if m]
        return f"{prefix}{max(nums, default=0) + 1}"

    def default_tag(self, t):
        sp = SPECS[t]
        if t in CONTACTS or t == "POWER_K":
            for it in (self.scene.sym_items() if self.scene else []):
                if it.type in ("COIL", "TIMER", "COUNTER", "THERMAL"):
                    return it.tag
            return "K1"
        return self.next_tag(sp.prefix) if sp.prefix else ""

    def view_center(self):
        return self.canvas.mapToScene(self.canvas.viewport().rect().center())

    def _free_pos(self, x, y):
        occupied = {(int(i.pos().x()), int(i.pos().y())) for i in self.scene.sym_items()}
        while (x, y) in occupied:
            x, y = x + GRID, y + GRID
        return x, y

    def add_component(self, type, pos=None):
        if self.simulation_running or self.scene is None:
            return
        pos = pos or self.view_center()
        x, y = self._free_pos(snap(pos.x()), snap(pos.y()))
        it = SymbolItem(type, self.default_tag(type))
        it.setPos(QPointF(x, y))
        self.undo_stack.push(ItemsCommand(self.scene, [it], True, "Bileşen ekle"))
        self.scene.clearSelection()
        it.setSelected(True)

    def add_block(self, name, pos=None):
        data = load_blocks().get(name)
        if self.simulation_running or not data or self.scene is None:
            return
        pos = pos or self.view_center()
        dx, dy = snap(pos.x()), snap(pos.y())
        try:
            items = [SymbolItem.from_dict(d, dx, dy) for d in data]
        except (ValueError, KeyError) as e:
            self.log(f"Blok eklenemedi: {html.escape(str(e))}", "err")
            return
        self.undo_stack.push(ItemsCommand(self.scene, items, True, "Blok ekle"))
        self.scene.clearSelection()
        for i in items:
            i.setSelected(True)

    def save_selection_block(self):
        sel = self.selected_items()
        if not sel:
            self.log("Önce kütüphaneye eklenecek bileşenleri seçin.", "warn")
            return
        name, ok = QInputDialog.getText(self, "Kullanıcı Bloğu", "Blok adı:")
        if not (ok and name.strip()):
            return
        mx, my = min(i.pos().x() for i in sel), min(i.pos().y() for i in sel)
        data = []
        for i in sel:
            d = i.to_dict()
            d["x"], d["y"] = d["x"] - mx, d["y"] - my
            data.append(d)
        blocks = load_blocks()
        blocks[name.strip()] = data
        save_blocks(blocks)
        self.library.rebuild()
        self.log(f"'{html.escape(name)}' bloğu kütüphaneye eklendi.", "ok")

    def delete_block(self, name):
        blocks = load_blocks()
        blocks.pop(name, None)
        save_blocks(blocks)
        self.library.rebuild()

    def delete_items(self, items):
        if self.simulation_running or not items:
            return
        self.undo_stack.push(ItemsCommand(self.scene, items, False, "Sil"))

    def duplicate_items(self, items):
        if self.simulation_running or not items:
            return
        new = [SymbolItem.from_dict(i.to_dict(), 40, 40) for i in items]
        self.undo_stack.push(ItemsCommand(self.scene, new, True, "Çoğalt"))
        self.scene.clearSelection()
        for n in new:
            n.setSelected(True)

    def copy_selection(self):
        sel = self.selected_items()
        if sel:
            self.clipboard, self.paste_count = [i.to_dict() for i in sel], 0

    def paste(self):
        if self.simulation_running or not self.clipboard or self.scene is None:
            return
        self.paste_count += 1
        off = 40 * self.paste_count
        new = [SymbolItem.from_dict(d, off, off) for d in self.clipboard]
        self.undo_stack.push(ItemsCommand(self.scene, new, True, "Yapıştır"))
        self.scene.clearSelection()
        for n in new:
            n.setSelected(True)

    def select_all(self):
        if not self.simulation_running and self.scene:
            for i in self.scene.sym_items():
                i.setSelected(True)

    def rotate_selected(self):
        if self.simulation_running:
            return
        sel = [i for i in self.selected_items() if i.spec.rot]
        if not sel:
            return
        self.undo_stack.beginMacro("Döndür")
        for it in sel:
            new = it.get_props()
            new["rot"] = (it.rot + 1) % 4
            self.undo_stack.push(PropCommand(it, it.get_props(), new, "Döndür"))
        self.undo_stack.endMacro()

    def align(self, mode):
        sel = self.selected_items()
        if self.simulation_running or len(sel) < 2:
            return
        rects = {i: i.mapRectToScene(i.shape().boundingRect()) for i in sel}
        moves = []

        def shift(it, dx, dy):
            old = it.pos()
            moves.append((it, QPointF(old), QPointF(snap(old.x() + dx), snap(old.y() + dy))))

        if mode in ("left", "right", "top", "bottom", "hc", "vc"):
            ref = {"left": min(r.left() for r in rects.values()), "right": max(r.right() for r in rects.values()),
                   "top": min(r.top() for r in rects.values()), "bottom": max(r.bottom() for r in rects.values()),
                   "hc": sum(r.center().x() for r in rects.values()) / len(rects),
                   "vc": sum(r.center().y() for r in rects.values()) / len(rects)}[mode]
            for it, r in rects.items():
                dx = dy = 0
                if mode == "left": dx = ref - r.left()
                elif mode == "right": dx = ref - r.right()
                elif mode == "hc": dx = ref - r.center().x()
                elif mode == "top": dy = ref - r.top()
                elif mode == "bottom": dy = ref - r.bottom()
                else: dy = ref - r.center().y()
                shift(it, dx, dy)
        elif len(sel) >= 3:
            horiz = mode == "dh"
            order = sorted(sel, key=lambda i: rects[i].center().x() if horiz else rects[i].center().y())
            c0 = rects[order[0]].center().x() if horiz else rects[order[0]].center().y()
            c1 = rects[order[-1]].center().x() if horiz else rects[order[-1]].center().y()
            for k, it in enumerate(order):
                cur = rects[it].center().x() if horiz else rects[it].center().y()
                target = c0 + (c1 - c0) * k / (len(order) - 1)
                shift(it, target - cur if horiz else 0, 0 if horiz else target - cur)
        moves = [m for m in moves if m[1] != m[2]]
        if moves:
            self.undo_stack.push(MoveCommand(moves, "Hizala"))

    def commit_item_props(self, it, new, text="Özellik değiştir"):
        old = it.get_props()
        if old != new:
            self.undo_stack.push(PropCommand(it, old, new, text))

    def edit_tag(self, it):
        text, ok = QInputDialog.getText(self, "Etiket", f"{SPECS[it.type].tr} etiketi:", text=it.tag)
        if ok and text.strip():
            new = it.get_props()
            new["tag"] = text.strip().upper().replace(" ", "")
            self.commit_item_props(it, new, "Etiket değiştir")

    def edit_timer(self, it):
        dlg = QDialog(self)
        dlg.setWindowTitle(f"{it.tag} zaman rölesi")
        form = QFormLayout(dlg)
        mode = QComboBox()
        mode.addItem("TON - Çekmede gecikmeli", "TON")
        mode.addItem("TOF - Düşmede gecikmeli", "TOF")
        mode.setCurrentIndex(max(0, mode.findData(it.timer_mode)))
        time = TimeInput(float(it.timer_value))
        buttons = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        buttons.accepted.connect(dlg.accept)
        buttons.rejected.connect(dlg.reject)
        form.addRow("Tür", mode)
        form.addRow("Süre", time)
        form.addRow(buttons)
        time.spin.setFocus()
        time.spin.selectAll()
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        time.spin.interpretText()
        new = it.get_props()
        new["timer_mode"] = mode.currentData()
        new["timer_value"] = time.seconds()
        self.commit_item_props(it, new, "Zaman rölesi ayarı")

    def item_menu_action(self, it, key):
        if key == "tag": self.edit_tag(it)
        elif key == "timer": self.edit_timer(it)
        elif key == "rotate": self.rotate_selected() if it.isSelected() else self._rotate_one(it)
        elif key == "dup": self.duplicate_items([it])
        elif key == "del": self.delete_items([it])
        elif key in ("ext", "short"):
            new = it.get_props()
            new["length"] = max(GRID, it.length + (GRID if key == "ext" else -GRID))
            self.commit_item_props(it, new, "Kablo uzunluğu")
        elif key == "auto": self.auto_connect_wire(it)
        elif key == "reset" and self.sim:
            self.sim.click_protect(it.cid)
            self.step_now(0)
        elif key.startswith("fault:"):
            self.set_fault(it, key[6:])

    def _rotate_one(self, it):
        new = it.get_props()
        new["rot"] = (it.rot + 1) % 4
        self.commit_item_props(it, new, "Döndür")

    # ==================================================================== kablo çizme / otomatik bağlama
    def create_wire_path(self, scene, p0, p1, vfirst=False):
        (x0, y0), (x1, y1) = p0, p1
        items = []

        def hw(xa, xb, y):
            if xa != xb:
                it = SymbolItem("WIRE_H", "", length=abs(xb - xa))
                it.setPos(QPointF(min(xa, xb), y - 20))
                items.append(it)

        def vw(x, ya, yb):
            if ya != yb:
                it = SymbolItem("WIRE_V", "", length=abs(yb - ya))
                it.setPos(QPointF(x - 20, min(ya, yb)))
                items.append(it)

        if vfirst:
            vw(x0, y0, y1); hw(x0, x1, y1)
        else:
            hw(x0, x1, y0); vw(x1, y0, y1)
        if items:
            self.undo_stack.push(ItemsCommand(scene, items, True, "Kablo çiz"))

    def auto_connect_selected(self):
        wires = [i for i in self.selected_items() if i.type in WIRES]
        if not wires:
            self.log("Önce bir kablo seçin (veya kabloya çift tıklayın).", "warn")
        for w in wires:
            self.auto_connect_wire(w)

    def auto_connect_wire(self, wire, max_range=400):
        """Kablonun iki ucunu aynı hat üzerindeki en yakın bara / bileşen ucu / kablo ucuna uzatır."""
        if self.simulation_running or wire.scene() is None:
            return
        sc = wire.scene()
        horiz = wire.type == "WIRE_H"
        pts = wire.term_points()
        (x1, y1), (x2, y2) = pts["1"], pts["2"]
        targets = []
        for it in sc.sym_items():
            if it is wire:
                continue
            targets.extend(it.term_points().values())
            if it.type in WIRES and it.type != wire.type:
                targets.extend(it.interior())
        if horiz:
            for b in sc.cfg.get("bars", []):
                if b["orient"] == "V" and b["start"] <= y1 <= b["end"]:
                    targets.append((b["pos"], y1))
            before = [q[0] for q in targets if q[1] == y1 and q[0] < x1]
            after = [q[0] for q in targets if q[1] == y1 and q[0] > x2]
            lo, hi = x1, x2
        else:
            before = [q[1] for q in targets if q[0] == x1 and q[1] < y1]
            after = [q[1] for q in targets if q[0] == x1 and q[1] > y2]
            lo, hi = y1, y2
        new_lo = max(before) if before and lo - max(before) <= max_range else lo
        new_hi = min(after) if after and min(after) - hi <= max_range else hi
        if (new_lo, new_hi) == (lo, hi):
            self.log("Kablonun hattında yakında bağlanabilecek bara/bileşen ucu bulunamadı (veya zaten bağlı).", "warn")
            return
        old_pos = QPointF(wire.pos())
        new_pos = QPointF(new_lo, wire.pos().y()) if horiz else QPointF(wire.pos().x(), new_lo)
        new = wire.get_props()
        new["length"] = int(new_hi - new_lo)
        self.undo_stack.beginMacro("Kabloyu otomatik bağla")
        self.undo_stack.push(PropCommand(wire, wire.get_props(), new, "Uzunluk"))
        self.undo_stack.push(MoveCommand([(wire, old_pos, new_pos)]))
        self.undo_stack.endMacro()
        self.log("Kablo yakındaki bara/bileşen uçlarına otomatik bağlandı.", "ok")

    # ==================================================================== araçlar
    def set_tool(self, name, quiet=False):
        self.tool = name
        self.tool_actions[name].setChecked(True)
        if name != "meter":
            self.clear_meter()
        for cv in self.canvases():
            if self.simulation_running or name != "select":
                cv.setDragMode(cv.DragMode.NoDrag)
            else:
                cv.setDragMode(cv.DragMode.RubberBandDrag)
            cv.setCursor(Qt.CursorShape.CrossCursor if name != "select" else Qt.CursorShape.ArrowCursor)
        if name == "meter" and not self.simulation_running and not quiet:
            self.log("Multimetre simülasyon çalışırken kullanılır: iki noktaya sırayla tıklayın.", "warn")

    def clear_meter(self):
        sc = self.meter_scene
        for it in self.meter_items:
            if sc is not None and it.scene() is sc:
                sc.removeItem(it)
        if self.meter_text is not None and sc is not None and self.meter_text.scene() is sc:
            sc.removeItem(self.meter_text)
        self.meter, self.meter_items, self.meter_text, self.meter_scene = [], [], None, None

    def meter_click(self, pt):
        if not self.sim:
            return
        if len(self.meter) >= 2:
            self.clear_meter()
        sc = self.scene
        self.meter_scene = sc
        self.meter.append((self.tabs.currentIndex(), pt))
        dot = QGraphicsEllipseItem(pt[0] - 6, pt[1] - 6, 12, 12)
        dot.setBrush(QBrush(QColor("#e74c3c" if len(self.meter) == 1 else "#2c3e50")))
        dot.setPen(QPen(QColor("white"), 2))
        dot.setZValue(20)
        sc.addItem(dot)
        self.meter_items.append(dot)
        if len(self.meter) == 2:
            self.meter_text = QGraphicsSimpleTextItem()
            self.meter_text.setBrush(QBrush(QColor("#c0392b")))
            f = self.meter_text.font()
            f.setPixelSize(16)
            f.setBold(True)
            self.meter_text.setFont(f)
            self.meter_text.setZValue(21)
            sc.addItem(self.meter_text)
        self.update_meter()

    def update_meter(self):
        if len(self.meter) == 2 and self.sim and self.meter_text is not None:
            (pg, a), (_, b) = self.meter
            v, kind = self.sim.measure(pg, a, b)
            self.meter_text.setText(f"{v:.1f} V {'~' if kind == 'AC' else '='}")
            self.meter_text.setPos((a[0] + b[0]) / 2 + 10, (a[1] + b[1]) / 2 - 24)

    # ==================================================================== baralar / besleme
    def edit_bars(self):
        sc = self.scene
        if self.simulation_running or sc is None:
            return
        cfg = sc.cfg
        dlg = QDialog(self)
        dlg.setWindowTitle("Besleme / Bara Ayarları")
        dlg.resize(820, 420)
        lay = QVBoxLayout(dlg)
        top = QFormLayout()
        preset = QComboBox()
        for k, v in prj.SUPPLIES.items():
            preset.addItem(v, k)
        preset.addItem("Özel (tabloyu düzenle)", "custom")
        preset.setCurrentIndex(max(0, preset.findData(cfg.get("supply", "custom"))))
        wsp, hsp = QSpinBox(), QSpinBox()
        for s, v in ((wsp, cfg["width"]), (hsp, cfg["height"])):
            s.setRange(400, 4000)
            s.setSingleStep(GRID)
            s.setValue(v)
        top.addRow("Besleme ön ayarı", preset)
        top.addRow("Genişlik (px)", wsp)
        top.addRow("Yükseklik (px)", hsp)
        lay.addLayout(top)
        cols = ["Ad", "Yön (V/H)", "Konum", "Başlangıç", "Bitiş", "Gerilim (V)", "Faz açısı (°)", "Tür", "Renk"]
        tbl = QTableWidget(0, len(cols))
        tbl.setHorizontalHeaderLabels(cols)
        lay.addWidget(tbl)

        def fill(bars):
            tbl.setRowCount(len(bars))
            for r, b in enumerate(bars):
                v = complex(*b["v"])
                vals = [b["name"], b["orient"], b["pos"], b["start"], b["end"], round(abs(v), 3),
                        round(math.degrees(math.atan2(v.imag, v.real)), 2), b.get("kind", "AC"), b.get("color", "")]
                for c, x in enumerate(vals):
                    tbl.setItem(r, c, QTableWidgetItem(str(x)))

        def on_preset():
            k = preset.currentData()
            if k != "custom":
                fill(prj.preset_bars(k, wsp.value(), hsp.value()))

        preset.activated.connect(lambda _i: on_preset())
        fill(cfg["bars"])
        hint = QLabel("Konum: dikey bara için x, yatay bara için y. İsimleri ( + / - , L1, 24V ...) ve gerilimleri "
                      "doğrudan düzenleyebilirsiniz.")
        hint.setWordWrap(True)
        lay.addWidget(hint)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        lay.addWidget(bb)
        if dlg.exec() != QDialog.DialogCode.Accepted:
            return
        try:
            bars = []
            for r in range(tbl.rowCount()):
                g = lambda c: tbl.item(r, c).text().strip()
                mag, ang = float(g(5)), math.radians(float(g(6)))
                orient = g(1).upper()
                if orient not in ("V", "H"):
                    raise ValueError("Yön V veya H olmalı")
                kind = g(7).upper() if g(7).upper() in ("AC", "DC") else "AC"
                bars.append({"name": g(0), "orient": orient, "pos": snap(float(g(2))), "start": snap(float(g(3))),
                             "end": snap(float(g(4))), "v": [round(mag * math.cos(ang), 6), round(mag * math.sin(ang), 6)],
                             "kind": kind, "color": g(8) or "#e74c3c"})
        except (ValueError, AttributeError) as e:
            QMessageBox.warning(self, "Hatalı değer", str(e))
            return
        new = dict(cfg)
        new.update(width=wsp.value(), height=hsp.value(), supply=preset.currentData(), bars=bars)
        if new != cfg:
            self.undo_stack.push(BarsCommand(self, sc, dict(cfg), new, "Bara ayarları"))

    # ==================================================================== simülasyon
    def build_simulator(self):
        pages, cid, self.cid_map = [], 0, {}
        for pi, sc in enumerate(self.all_scenes()):
            bars = [Bar(pi, b["name"], b["orient"], b["pos"], b["start"], b["end"], complex(*b["v"]),
                        b.get("kind", "AC"), b.get("color", "#e74c3c")) for b in sc.cfg["bars"]]
            comps = []
            for it in sc.sym_items():
                props = {k: getattr(it, k) for k in PROP_DEFAULTS}
                comps.append(Comp(cid, it.type, it.tag, pi, int(round(it.pos().x())), int(round(it.pos().y())),
                                  it.rot, it.length, **props))
                it.cid, it.page_idx = cid, pi
                self.cid_map[cid] = it
                cid += 1
            pages.append({"bars": bars, "comps": comps})
        return Simulator(pages), cid

    def start_simulation(self):
        if self.simulation_running:
            return
        sim, n = self.build_simulator()
        if n == 0:
            self.log("Devre boş. Önce bileşen ekleyin.", "warn")
            return
        for w in sim.validate():
            self.log("Uyarı: " + html.escape(w), "warn")
        self.sim, self.simulation_running, self.paused, self.fault_shown = sim, True, False, False
        self.sim_faults = {}
        SymbolItem.bar_colors = [b.color for b in sim.bars]
        for sc in self.all_scenes():
            sc.clearSelection()
        for it in self.cid_map.values():
            it.sim_on, it.st, it.tinfo, it._key = True, None, {}, None
            it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, False)
            it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, False)
        self.timing.clear()
        self._sim_ui(True)
        self.set_tool(self.tool, quiet=True)
        self.set_status("▶ Simülasyon çalışıyor", "#27ae60")
        self.log("<b>[SİMÜLASYON BAŞLATILDI]</b> Butona basılı tutun (Ctrl+tık kilitler). Sağ tık: arıza ekle. "
                 "Koruma elemanlarına tıklayarak reset yapın.", "ok")
        self._last = time.monotonic()
        self.step_now(0.0)
        self.sim_timer.start()

    def _sim_ui(self, running):
        self.btn_play.setEnabled(not running)
        self.act_start.setEnabled(not running)
        for w in (self.btn_pause, self.btn_step, self.btn_stop, self.act_pause, self.act_step, self.act_stop):
            w.setEnabled(running)
        for a in self.edit_actions:
            a.setEnabled(not running)

    def stop_simulation(self):
        if not self.simulation_running:
            return
        self.sim_timer.stop()
        self.simulation_running = False
        self.clear_meter()
        for it, old in self.sim_faults.items():
            it.fault = old
        self.sim_faults = {}
        for it in self.cid_map.values():
            it.sim_on, it.st, it.tinfo, it._key, it.hide_fault = False, None, {}, None, False
            it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
            it.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
            it.update()
        self.sim, self.cid_map = None, {}
        self._sim_ui(False)
        self.set_tool(self.tool, quiet=True)
        self.table.setRowCount(0)
        self._table_key = None
        self.set_status("Düzenleme modu", "#7f8c8d")
        self.log("<b>[SİMÜLASYON DURDURULDU]</b>")

    def toggle_pause(self):
        if not self.simulation_running:
            return
        self.paused = not self.paused
        if self.paused:
            self.sim_timer.stop()
            self.set_status("⏸ Duraklatıldı (F10: adım)", "#f39c12")
        else:
            self._last = time.monotonic()
            self.sim_timer.start()
            self.set_status("▶ Simülasyon çalışıyor", "#27ae60")

    def step_once(self):
        if self.simulation_running and self.paused and not self.sim.fault:
            self.step_now(0.1 * self.time_scale)

    def set_time_scale(self, s):
        self.time_scale = float(s)

    def on_tick(self):
        now = time.monotonic()
        dt = min(now - self._last, 0.5) * self.time_scale
        self._last = now
        self.step_now(dt)

    def step_now(self, dt):
        s = self.sim
        if s is None:
            return
        s.step(dt)
        self.flow_phase = (self.flow_phase + 0.06) % 1.0
        for sc in self.all_scenes():
            sc.flow_phase = self.flow_phase
        self.refresh_view()

    def refresh_view(self):
        s = self.sim
        for lvl, msg in s.drain_events():
            self.log(html.escape(msg), lvl)
        for cid, it in self.cid_map.items():
            c, st = s.by_id[cid], s.st[cid]
            if it.type in ("MOTOR", "MOTOR3") and st["on"]:
                it.angle = (it.angle + int(10 + 25 * st["frac"])) % 360
            tinfo = {n: s.net_info(c.page, *pt) for n, pt in c.pts.items()}
            it.apply_sim(st, tinfo, self.flow_on)
        self.refresh_table()
        self.timing.record(s.t, s.signals())
        self.update_meter()
        if s.fault and not self.fault_shown:
            self.fault_shown = True
            self.sim_timer.stop()
            self.set_status("⚠ KISA DEVRE - SİGORTA ATTI", "#e74c3c")
            self.log("⚠ KISA DEVRE! Turuncu hat kısa devre yolunu gösterir. Düzeltmek için simülasyonu durdurun.", "err")
            QTimer.singleShot(0, lambda: QMessageBox.critical(
                self, "Kısa Devre",
                "Farklı potansiyelli baralar arasında koruma elemanı olmadan doğrudan iletken yol var!\n"
                "Sigorta attı. Simülasyonu durdurup devreyi düzeltin (araya sigorta/MCB eklemek bu durumda "
                "devreyi güvenle açtırır)."))

    def refresh_table(self):
        s = self.sim
        rows = []
        for c in s.comps:
            if c.type in LOADS1 or c.type == "MOTOR3" or c.type in HEAT:
                st = s.st[c.id]
                if c.type == "TIMER":
                    txt = "KONTAK AKTİF" if st["done"] else (f"SAYIYOR ({max(c.p['timer_value'] - st['elapsed'], 0):.1f}s)"
                                                              if st["on"] and c.p["timer_mode"] == "TON" else "—")
                elif c.type == "COUNTER":
                    txt = f"{st['count']}/{c.p['preset']}" + (" DOLDU" if st["done"] else "")
                elif c.type in HEAT:
                    txt = "AÇTI" if st["tripped"] else ("KAPALI" if st["off"] else f"ısı %{100 * st['heat'] / HEAT[c.type][0]:.0f}")
                else:
                    txt = "YANDI" if st["burned"] else ("ENERJİLİ" if st["on"] else "—")
                rows.append((c.type, c.tag, SPECS[c.type].tr, txt, f"{st['v']:.0f} V / {st['i']:.2f} A", st["on"] or st["done"] or st["tripped"]))
        rows.sort(key=lambda r: (r[0], r[1]))
        key = tuple(rows)
        if key == self._table_key:
            return
        self._table_key = key
        self.table.setRowCount(len(rows))
        for r, (_t, tag, typ, txt, va, active) in enumerate(rows):
            for col, v in enumerate((tag, typ, txt, va)):
                cell = QTableWidgetItem(v)
                if active:
                    cell.setBackground(QBrush(QColor("#2e7d32" if self.theme_name == "dark" else "#abebc6")))
                self.table.setItem(r, col, cell)

    def sim_press(self, it, ctrl):
        s = self.sim
        if s is None or s.fault:
            return
        if it.type in OPERATORS:
            s.operator_press(it.cid, ctrl)
        elif it.type in PROTECT1 or it.type in PROTECT3:
            s.click_protect(it.cid)
        self.step_now(0)

    def sim_release(self, it):
        if self.sim and it.type in OPERATORS and not self.sim.fault:
            self.sim.operator_release(it.cid)
            self.step_now(0)

    # ==================================================================== arızalar
    def set_fault(self, it, code):
        if self.simulation_running and self.sim:
            self.sim_faults.setdefault(it, it.fault)
            it.fault = code
            it.hide_fault = False
            self.sim.set_fault(it.cid, code)
            self.step_now(0)
            it.update()
        else:
            new = it.get_props()
            new["fault"] = code
            self.commit_item_props(it, new, "Arıza")

    def random_fault(self):
        if not self.simulation_running:
            self.log("Gizli arıza simülasyon sırasında eklenir: önce F5 ile başlatın.", "warn")
            return
        cand = [i for i in self.cid_map.values() if fault_options(i.type) and not i.fault]
        if not cand:
            return
        it = random.choice(cand)
        code = random.choice(fault_options(it.type))
        self.set_fault(it, code)
        it.hide_fault = True
        it.update()
        self.log("🔧 Devreye gizli bir arıza eklendi. Multimetre ve davranışları inceleyerek bulun!", "warn")

    def reveal_faults(self):
        found = [i for i in self.all_items() if i.fault]
        for i in found:
            i.hide_fault = False
            i.update()
        if found:
            self.log("Arızalar: " + ", ".join(
                f"{html.escape(i.tag or SPECS[i.type].tr)} → {FAULT_LABELS[i.fault][0]}" for i in found), "warn")
        else:
            self.log("Devrede arıza yok.", "ok")

    def clear_faults(self):
        items = [i for i in self.all_items() if i.fault]
        if self.simulation_running:
            for i in items:
                self.set_fault(i, "")
        elif items:
            self.undo_stack.beginMacro("Arızaları temizle")
            for i in items:
                new = i.get_props()
                new["fault"] = ""
                self.undo_stack.push(PropCommand(i, i.get_props(), new, "Arıza"))
            self.undo_stack.endMacro()

    # ==================================================================== doğrulama
    def run_validation(self):
        sim, n = self.build_simulator()
        warns = sim.validate()
        for w in warns:
            self.log("Uyarı: " + html.escape(w), "warn")
        if not warns:
            self.log(f"✔ Doğrulama tamam: {n} bileşen, sorun bulunamadı.", "ok")

    # ==================================================================== görünüm / ayarlar
    def set_dark(self, on):
        self.theme_name = "dark" if on else "light"
        apply_app_theme(self.theme_name)
        self.settings.setValue("theme", self.theme_name)
        for sc in self.all_scenes():
            sc.update()
        self._table_key = None

    def set_terms(self, on):
        SymbolItem.show_terms = on
        self.settings.setValue("terms", on)
        for it in self.all_items():
            it.update()

    def set_flow(self, on):
        self.flow_on = on
        self.settings.setValue("flow", on)
        for sc in self.all_scenes():
            sc.flow_on = on

    def set_language(self, lang):
        self.settings.setValue("lang", lang)
        QMessageBox.information(self, "Dil / Language",
                                "Dil değişikliği uygulamayı yeniden başlatınca geçerli olur.\n"
                                "Language change takes effect after restart.")

    # ==================================================================== dosya işlemleri
    def _item_data(self, it):
        d = it.to_dict()
        if it in self.sim_faults:            # simülasyonda eklenen geçici arıza dosyaya yazılmaz
            d["fault"] = self.sim_faults[it]
        return d

    def project_data(self):
        pages = []
        for cv in self.canvases():
            sc = cv.scene_obj
            items = sorted(sc.sym_items(), key=lambda i: (i.pos().y(), i.pos().x()))
            pages.append({**sc.cfg, "items": [self._item_data(i) for i in items]})
        return {"version": prj.VERSION, "meta": self.meta, "pages": pages}

    def load_project(self, data):
        data = prj.migrate(data)
        prj.check_project(data)
        self.stop_simulation()
        self.undo_stack.clear()
        self.clipboard = []
        while self.tabs.count():
            w = self.tabs.widget(0)
            self.tabs.removeTab(0)
            w.deleteLater()
        self.meta = data["meta"]
        for pg in data["pages"]:
            self.add_page(pg)
        self.tabs.setCurrentIndex(0)
        self.undo_stack.setClean()
        self.after_edit()
        QTimer.singleShot(0, lambda: self.canvas.fit() if self.canvas else None)

    def confirm_discard(self):
        if self.undo_stack.isClean():
            return True
        r = QMessageBox.question(self, "Kaydedilmemiş değişiklikler",
                                 "Projede kaydedilmemiş değişiklikler var. Kaydedilsin mi?",
                                 QMessageBox.StandardButton.Save | QMessageBox.StandardButton.Discard |
                                 QMessageBox.StandardButton.Cancel)
        if r == QMessageBox.StandardButton.Save:
            return self.save_project()
        return r == QMessageBox.StandardButton.Discard

    def ask_supply(self, default="AC1"):
        """Besleme türünü sorar (1~, DC, 3~). İptalde None."""
        keys = list(prj.SUPPLIES)
        labels = [prj.SUPPLIES[k] for k in keys]
        label, ok = QInputDialog.getItem(
            self, "Besleme Türü", "Besleme (sonradan Devre > Besleme / Bara Ayarları'ndan değiştirilebilir):",
            labels, keys.index(default) if default in keys else 0, False)
        return keys[labels.index(label)] if ok else None

    def new_project(self):
        if self.confirm_discard():
            sup = self.ask_supply("AC1")
            if sup is None:
                return
            self.load_project(prj.new_project(sup))
            self.current_file = None
            self.update_title()

    def save_project(self, save_as=False):
        path = self.current_file
        if save_as or not path:
            path, _ = QFileDialog.getSaveFileName(self, "Projeyi Kaydet", "", "AKE Kumanda Projesi (*.ake)")
            if not path:
                return False
            if not path.lower().endswith(".ake"):
                path += ".ake"
        try:
            prj.save_json_atomic(path, self.project_data())
        except Exception as e:                                  # noqa - kullanıcıya her durumda açıkla
            log_error("kayıt", e)
            hint = ""
            if isinstance(e, PermissionError):
                hint = "\n\nBu klasöre yazma izniniz yok. Başka bir klasör (ör. Belgeler) seçin."
            elif isinstance(e, OSError):
                hint = "\n\nDosya adını, disk doluluğunu ve klasör iznini kontrol edin."
            QMessageBox.critical(self, "Kayıt Hatası", f"{type(e).__name__}: {e}{hint}\n\nAyrıntı: {ERRLOG}")
            return False
        self.current_file = path
        self.undo_stack.setClean()
        self.add_recent(path)
        self.update_title()
        self.remove_autosave()
        self.log(f"Kaydedildi: {html.escape(path)}", "ok")
        return True

    def open_project(self, path=None):
        if not self.confirm_discard():
            return
        if not path:
            path, _ = QFileDialog.getOpenFileName(self, "Proje Aç", "", "AKE Kumanda Projesi (*.ake)")
        if not path:
            return
        self.open_path(path)

    def open_path(self, path):
        try:
            with open(path, "r", encoding="utf-8") as f:
                data = json.load(f)
            self.load_project(data)
        except (OSError, ValueError, KeyError, TypeError) as e:
            QMessageBox.critical(self, "Dosya Açılamadı", f"Geçersiz veya bozuk proje dosyası:\n{e}")
            self.log(f"Dosya açılamadı: {html.escape(str(e))}", "err")
            return
        self.current_file = path
        self.add_recent(path)
        self.update_title()
        self.log(f"Yüklendi: {html.escape(path)}", "ok")

    def load_example(self, i):
        if self.confirm_discard():
            self.load_project(EXAMPLES[i][2]())
            self.current_file = None
            self.update_title()
            self.log(f"Örnek yüklendi: {html.escape(EXAMPLES[i][0])}. F5 ile çalıştırın.", "ok")

    def add_recent(self, path):
        self.settings.setValue("recent", prj.push_recent(self.settings.value("recent"), path))
        self.rebuild_recent()

    def rebuild_recent(self):
        self.recent_menu.clear()
        rec = prj.recent_list(self.settings.value("recent"))
        for p in rec:
            a = QAction(p, self)
            a.triggered.connect(lambda _c=False, q=p: self.open_project(q))
            self.recent_menu.addAction(a)
        self.recent_menu.setEnabled(bool(rec))

    # ---- otomatik kaydetme ve kurtarma
    def autosave(self):
        if self.undo_stack.isClean():
            return
        try:
            HOME.mkdir(parents=True, exist_ok=True)
            prj.save_json_atomic(AUTOSAVE, self.project_data())
        except Exception as e:                                  # noqa - otomatik kayıt sessiz kalmalı
            log_error("otomatik kayıt", e)

    def remove_autosave(self):
        try:
            AUTOSAVE.unlink()
        except OSError:
            pass

    def check_recovery(self):
        if AUTOSAVE.exists() and self.undo_stack.isClean():
            r = QMessageBox.question(self, "Kurtarma", "Önceki oturumdan kaydedilmemiş bir çalışma bulundu. "
                                                       "Geri yüklensin mi?")
            if r == QMessageBox.StandardButton.Yes:
                try:
                    self.load_project(json.loads(AUTOSAVE.read_text(encoding="utf-8")))
                    self.undo_stack.push(QUndoCommand("Kurtarıldı"))
                    self.log("Önceki oturum geri yüklendi. Lütfen Kaydet ile saklayın.", "ok")
                    return
                except (OSError, ValueError, KeyError, TypeError) as e:
                    self.log(f"Kurtarma başarısız: {html.escape(str(e))}", "err")
            self.remove_autosave()

    # ---- dışa aktarma
    def edit_meta(self):
        dlg = QDialog(self)
        dlg.setWindowTitle("Antet Bilgileri")
        form = QFormLayout(dlg)
        edits = {}
        for key, label in (("title", "Proje / Çizim adı"), ("company", "Firma / Okul"), ("drawn", "Çizen"),
                           ("checked", "Kontrol"), ("date", "Tarih"), ("rev", "Revizyon")):
            e = QLineEdit(self.meta.get(key, ""))
            edits[key] = e
            form.addRow(label, e)
        bb = QDialogButtonBox(QDialogButtonBox.StandardButton.Ok | QDialogButtonBox.StandardButton.Cancel)
        bb.accepted.connect(dlg.accept)
        bb.rejected.connect(dlg.reject)
        form.addRow(bb)
        if dlg.exec() == QDialog.DialogCode.Accepted:
            self.meta = {k: e.text() for k, e in edits.items()}
            self._dirty()

    def export_sheet(self, fmt):
        self.stop_simulation()
        paper, ok = QInputDialog.getItem(self, "Kağıt Boyutu", "Boyut:", ["A4", "A3"], 0, False)
        if not ok:
            return
        path, _ = QFileDialog.getSaveFileName(self, "Şemayı Dışa Aktar", "", f"{fmt.upper()} (*.{fmt})")
        if not path:
            return
        if not path.lower().endswith("." + fmt):
            path += "." + fmt
        try:
            files = exporter.export_sheets(self.all_scenes(), [self.tabs.tabText(i) for i in range(self.tabs.count())],
                                           path, fmt, paper, self.meta)
        except Exception as e:                              # noqa
            QMessageBox.critical(self, "Dışa aktarma hatası", str(e))
            return
        self.log("Şema yazıldı: " + html.escape(", ".join(files)), "ok")

    def export_png(self):
        path, _ = QFileDialog.getSaveFileName(self, "PNG Olarak Dışa Aktar", "", "PNG (*.png)")
        if path:
            path = path if path.lower().endswith(".png") else path + ".png"
            ok = exporter.export_png(self.scene, path)
            self.log(("Görüntü kaydedildi: " + html.escape(path)) if ok else "Görüntü kaydedilemedi.",
                     "ok" if ok else "err")

    def _save_table(self, title, header, rows):
        path, _ = QFileDialog.getSaveFileName(self, title, "", "CSV (*.csv);;Excel (*.xlsx)")
        if not path:
            return
        try:
            if path.lower().endswith(".xlsx"):
                import openpyxl
                wb = openpyxl.Workbook()
                ws = wb.active
                ws.append(header)
                for r in rows:
                    ws.append(r)
                wb.save(path)
            else:
                path = path if path.lower().endswith(".csv") else path + ".csv"
                prj.write_csv(path, header, rows)
        except ImportError:
            QMessageBox.warning(self, "Excel", "Excel (.xlsx) için 'pip install openpyxl' gerekir. CSV olarak kaydedin.")
            return
        except OSError as e:
            QMessageBox.critical(self, "Hata", str(e))
            return
        self.log(f"Kaydedildi: {html.escape(path)}", "ok")

    def export_bom(self):
        self._save_table("Malzeme Listesi", prj.BOM_HEADER, prj.bom_rows(self.project_data(), i18n.LANG))

    def toggle_wiring(self, on):
        if on:
            self.wire_timer.start(800)
        else:
            self.wire_timer.stop()
        self.refresh_wiring()

    def refresh_wiring(self):
        """Numaraları yeniden hesaplar; çizim değiştikçe güncel kalır."""
        on = self.wire_action.isChecked()
        rows, labels, pins, sim = kablo.wiring(self.project_data())
        cid = 0
        for page, cv in enumerate(self.canvases()):
            scene = cv.scene_obj
            for item in sorted(scene.sym_items(), key=lambda i: (i.pos().y(), i.pos().x())):
                new = pins.get(cid) if on else None
                if getattr(item, "pins", None) != new:
                    item.pins = new
                    item.update()
                cid += 1
            text = labels.get(page, []) if on else []
            if scene.wire_labels != text:
                scene.wire_labels = text
                scene.update()

    def open_fault_practice(self):
        if getattr(self, "practice", None) is None:
            self.practice = ArizaPaneli(self)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.practice)
        self.practice.show()
        self.practice.raise_()

    def open_tasks(self):
        if getattr(self, "tasks_dock", None) is None:
            self.tasks_dock = GorevPaneli(self)
            self.addDockWidget(Qt.DockWidgetArea.RightDockWidgetArea, self.tasks_dock)
        self.tasks_dock.show()
        self.tasks_dock.raise_()

    def export_wiring(self):
        self._save_table("Montaj Listesi", kablo.HEADER, kablo.wiring(self.project_data())[0])

    def export_netlist(self):
        self._save_table("Bağlantı Listesi", prj.NET_HEADER, prj.netlist_rows(self.project_data()))

    # ==================================================================== yardım / kapanış
    def show_help(self):
        QMessageBox.information(self, "Kullanım Kılavuzu", (
            "• Kütüphaneden sürükleyin veya tıklayın. R: döndür. Çift tık: etiket. Özellikler panelinden "
            "gerilim, güç, süre, akım değerlerini düzenleyin.\n"
            "• W: kablo çiz (sürükle; Shift: önce dikey). Kabloya çift tık: en yakın bara/bileşen ucuna kadar uzar. "
            "Orta tuş: kaydır. Ctrl+tekerlek: yakınlaştır.\n"
            "• Kablolar yalnızca uçlarında birleşir; kesişen kablolar birleşmez (Düğüm koyun).\n"
            "• Baralara çift tık: isim, gerilim, besleme (1~, DC, 3~) ayarları.\n"
            "• Kontak etiketi bobin/zaman rölesi/sayaç/termik röle etiketiyle aynıysa onunla çalışır.\n"
            "• F5: simülasyon, F7: duraklat, F10: adım, F6: durdur. Butona basılı tutun; Ctrl+tık kilitler.\n"
            "• Sağ tık (simülasyonda da): arıza ekle. Simülasyon > Rastgele Gizli Arıza: arıza bulma egzersizi.\n"
            "• M: multimetre (simülasyon sırasında iki noktaya tıklayın).\n"
            "• Sınır anahtarı (NO/NC): simülasyonda tıkla = basılı, tekrar tıkla = bırak. Aynı etiketli iki anahtar "
            "tek gövde gibi birlikte hareket eder.\n"
            "• Çift yollu (jog) buton: üstte NC (1-2), altta NO (3-4). Basılı tutunca NC açar, NO kapatır; "
            "bırakınca önce NO açılır, NC kısa süre sonra kapanır (röle düşsün diye).\n"
            "• 3~ için: Devre > Besleme / Bara Ayarları veya Yeni Sayfa/Yeni Proje'de '3~ 400 V güç + 230 V kumanda' seçin. "
            "Güç devresini 3~ sayfada, kumandayı 1~ sayfada çizebilirsiniz; sayfalar etiketlerle (K1, F1) haberleşir.\n"
            "• Koruma elemanları (sigorta, MCB, termik) aşırı akımda açar; üzerine tıklayarak reset yapın.\n"
            "• Akım noktaları yönü basitleştirilmiş gösterir (yatay: soldan sağa, dikey: yukarıdan aşağı)."))

    def _on_stack_changed(self, title_only=False):
        """Geri al yığını sinyali. Kapanırken Qt nesneleri silinmiş olabilir; o durumda sessizce çık."""
        if self._closing:
            return
        try:
            self.update_title() if title_only else self.after_edit()
        except RuntimeError:                       # "wrapped C/C++ object ... has been deleted"
            pass

    def _shutdown(self):
        """Kapanış hazırlığı: zamanlayıcıları durdur, sinyalleri kes, yığını sessizce boşalt."""
        if self._closing:
            return
        self._closing = True
        for tm in (getattr(self, "sim_timer", None), getattr(self, "autosave_timer", None)):
            try:
                if tm is not None:
                    tm.stop()
            except RuntimeError:
                pass
        for sig in (self.undo_stack.indexChanged, self.undo_stack.cleanChanged):
            try:
                sig.disconnect()
            except (TypeError, RuntimeError):
                pass
        try:
            self.undo_stack.clear()
        except RuntimeError:
            pass

    def closeEvent(self, e):
        self.stop_simulation()
        if not self.confirm_discard():
            e.ignore()
            return
        self.settings.setValue("geometry", self.saveGeometry())
        self.settings.setValue("state", self.saveState())
        self.remove_autosave()
        self._shutdown()
        e.accept()


def _excepthook(exc_type, exc, tb):
    # PyQt6, yakalanmamış hatada uygulamayı kapatır; bunun yerine hatayı göster.
    msg = "".join(traceback.format_exception(exc_type, exc, tb))
    sys.stderr.write(msg)
    log_error("beklenmeyen hata", exc)
    try:
        QMessageBox.critical(None, "Beklenmeyen Hata", msg[-1500:] + f"\n\nKayıt: {ERRLOG}")
    except Exception:                                       # noqa
        pass


def main():
    app = QApplication(sys.argv)
    app.setStyle("Fusion")
    sys.excepthook = _excepthook
    icon = Path(__file__).resolve().parent.parent / "assets" / "ake_kumanda.png"
    if icon.exists():
        app.setWindowIcon(QIcon(str(icon)))
    win = MainWindow()
    win.show()
    sys.exit(app.exec())
