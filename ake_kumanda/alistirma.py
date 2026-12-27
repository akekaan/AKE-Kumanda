"""Arıza bulma alıştırması: gizli arıza, süre, bildirim, puan ve sonuç listesi."""
import json, random, time

from PyQt6.QtCore import QTimer
from PyQt6.QtWidgets import (QComboBox, QDockWidget, QFormLayout, QLabel, QLineEdit, QPushButton,
                             QSpinBox, QWidget)

from . import kablo
from .catalog import CONTACTS, FAULT_LABELS, SPECS, WIRES, fault_options

HEADER = ["Tarih", "Ad", "Arıza sayısı", "Süre (sn)", "Yanlış tahmin", "Puan", "Sonuç"]


class ArizaPaneli(QDockWidget):
    def __init__(self, main):
        super().__init__("Arıza Bulma Alıştırması", main)
        self.main, self.entries, self.left, self.running = main, {}, [], False
        body = QWidget()
        form = QFormLayout(body)
        self.name, self.count = QLineEdit(), QSpinBox()
        self.count.setRange(1, 3)
        self.info = QLabel("Çalışan bir devre açıp Başlat'a bas.")
        self.info.setWordWrap(True)
        self.part, self.kind = QComboBox(), QComboBox()
        self.part.currentTextChanged.connect(self._kinds)
        self.start_btn, self.report_btn, self.quit_btn, save = (
            QPushButton(t) for t in ("Başlat", "Arızayı Bildir", "Pes Et", "Sonuçları Dışa Aktar"))
        self.start_btn.clicked.connect(self.start)
        self.report_btn.clicked.connect(self.report)
        self.quit_btn.clicked.connect(lambda: self.finish("pes edildi"))
        save.clicked.connect(lambda: main._save_table("Arıza Bulma Sonuçları", HEADER, self.history()))
        for label, widget in (("Ad", self.name), ("Arıza sayısı", self.count), ("", self.start_btn),
                              ("Arızalı eleman", self.part), ("Arıza türü", self.kind),
                              ("", self.report_btn), ("", self.quit_btn), ("", self.info), ("", save)):
            form.addRow(label, widget)
        self.setWidget(body)
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._watch)
        self._enable(False)

    def history(self):
        return json.loads(self.main.settings.value("ariza_sonuclari", "[]"))

    def _enable(self, on):
        self.running = on
        for w in (self.part, self.kind, self.report_btn, self.quit_btn):
            w.setEnabled(on)
        self.start_btn.setEnabled(not on)

    def _collect(self):
        """Arıza konabilecek elemanlar: görünen ad -> [(öğe, türü)]."""
        _, _, pins, sim = kablo.wiring(self.main.project_data())
        self.entries = {}
        for c in sim.comps:
            item = self.main.cid_map.get(c.id)
            if item is None or not fault_options(c.type) or item.fault:
                continue
            if c.type in WIRES:
                if not getattr(c, "no", ""):
                    continue
                label = f"Kablo {c.no}"
            else:
                label = f"{c.tag or SPECS[c.type].tr} – {SPECS[c.type].tr}"
                if c.type in CONTACTS:
                    label += f" ({pins[c.id]['1']}-{pins[c.id]['2']})"
            self.entries.setdefault(label, []).append((item, c.type))

    def start(self):
        if not self.main.simulation_running:
            self.main.start_simulation()
        if not self.main.simulation_running:
            self.info.setText("Simülasyon başlatılamadı (devre hatası olabilir).")
            return
        self.main.wire_action.setChecked(True)      # kablolar numarayla seçiliyor
        self._collect()
        if len(self.entries) < self.count.value():
            self.info.setText("Bu devrede yeterli eleman yok.")
            return
        self.left = []
        for label in random.sample(sorted(self.entries), self.count.value()):
            item, kind = random.choice(self.entries[label])
            code = random.choice(fault_options(kind))
            self.main.set_fault(item, code)
            item.hide_fault = True
            item.update()
            self.left.append((item, code))
        self.total, self.wrong, self.began = len(self.left), 0, time.monotonic()
        self.part.clear()
        self.part.addItems(sorted(self.entries))
        self._enable(True)
        self.timer.start(500)
        self.info.setText(f"{self.total} gizli arıza var. Butonları dene, multimetreyle ölç.")

    def _kinds(self, label):
        self.kind.clear()
        if label in self.entries:
            for code in fault_options(self.entries[label][0][1]):
                self.kind.addItem(FAULT_LABELS[code][0], code)

    def report(self):
        items = [i for i, _ in self.entries.get(self.part.currentText(), [])]
        hit = next((f for f in self.left if f[0] in items and f[1] == self.kind.currentData()), None)
        if not hit:
            self.wrong += 1
            where = any(i in items for i, _ in self.left)
            self.info.setText("Eleman doğru, arıza türü yanlış." if where else "Yanlış. Tekrar ölç.")
            return
        self.left.remove(hit)
        hit[0].hide_fault = False
        hit[0].update()
        if self.left:
            self.info.setText(f"Doğru! {len(self.left)} arıza kaldı.")
        else:
            self.finish("bulundu")

    def _watch(self):
        if not self.main.simulation_running:
            self.finish("yarıda bırakıldı")
        elif any(not i.hide_fault for i, _ in self.left):
            self.finish("arızalar gösterildi")
        else:
            self.setWindowTitle(f"Arıza Bulma – {int(time.monotonic() - self.began)} sn")

    def finish(self, result):
        if not self.running:
            return
        self.timer.stop()
        seconds = int(time.monotonic() - self.began)
        score = max(10, 100 - 15 * self.wrong - 5 * (seconds // 60)) if result == "bulundu" else 0
        answers = []
        for item, code in self.left:
            label = next(k for k, v in self.entries.items() if any(i is item for i, _ in v))
            answers.append(f"{label}: {FAULT_LABELS[code][0]}")
            item.hide_fault = False
            item.update()
        self._enable(False)
        row = [time.strftime("%Y-%m-%d %H:%M"), self.name.text(), self.total, seconds, self.wrong, score, result]
        self.main.settings.setValue("ariza_sonuclari", json.dumps(self.history() + [row], ensure_ascii=False))
        self.info.setText(f"{result.capitalize()}. Puan: {score}, süre: {seconds} sn, yanlış: {self.wrong}."
                          + (" Cevap: " + "; ".join(answers) if answers else ""))
