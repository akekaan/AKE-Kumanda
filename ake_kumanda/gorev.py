"""Görev/sınav modu: devreyi çizimine göre değil davranışına göre sınar."""
from PyQt6.QtWidgets import QComboBox, QDockWidget, QLabel, QPushButton, QTextBrowser, QVBoxLayout, QWidget

from .project import make_simulator


def _s(action, expect, text):
    return action, expect.split(), text


STOP = [_s("+S0", "!K1 !K2 !K3", "S0 her şeyi durdurmalı"), _s("-S0", "!K1 !K2 !K3", "S0 bırakılınca kendiliğinden çalışmamalı")]
# eylem: "+S1" bas, "-S1" bırak, sayı: o kadar saniye bekle.  beklenen: "K1" çekili, "!K1" bırakmış
TASKS = [
    ("Kesik çalıştırma", "K1, S1 basılı tutulduğu sürece çeksin.", ("S1", "K1"), (), [
        _s("+S1", "K1", "S1'e basınca K1 çekmeli"), _s("-S1", "!K1", "S1 bırakılınca K1 bırakmalı")]),
    ("Mühürleme", "S1 (NO) K1'i çalıştırsın, bırakınca çalışmaya devam etsin, S0 (NC) durdursun.", ("S0", "S1", "K1"), (), [
        _s("+S1", "K1", "S1'e basınca K1 çekmeli"), _s("-S1", "K1", "S1 bırakılınca K1 çekili kalmalı (mühürleme)")] + STOP),
    ("İleri-geri (kilitlemeli)", "S1 ileri (K1), S2 geri (K2), S0 dur. K1 ile K2 asla birlikte çekmesin.",
     ("S0", "S1", "S2", "K1", "K2"), ("K1", "K2"), [
        _s("+S1", "K1 !K2", "S1 ileriyi (K1) çalıştırmalı"), _s("-S1", "K1", "K1 mühürlenmeli"),
        _s("+S2", "K1 !K2", "İleri çalışırken S2 geriyi açmamalı (kilitleme)"), _s("-S2", "K1 !K2", "K1 çalışmaya devam etmeli")]
     + STOP + [_s("+S2", "K2 !K1", "S2 geriyi (K2) çalıştırmalı"), _s("-S2", "K2", "K2 mühürlenmeli")] + STOP),
    ("Sıralı çalışma", "S1 ile K1; K1 çalışmadan S2, K2'yi açamasın; S0 ikisini durdursun.", ("S0", "S1", "S2", "K1", "K2"), (), [
        _s("+S2", "!K2", "K1 çalışmadan S2, K2'yi açmamalı"), _s("-S2", "!K2", "K2 kapalı kalmalı"),
        _s("+S1", "K1", "S1, K1'i çalıştırmalı"), _s("-S1", "K1", "K1 mühürlenmeli"),
        _s("+S2", "K1 K2", "K1 çalışırken S2, K2'yi açmalı"), _s("-S2", "K1 K2", "K2 mühürlenmeli")] + STOP),
    ("Zaman gecikmeli (5 sn)", "S1 ile K1 hemen, K2 5 saniye sonra çalışsın; S0 durdursun.", ("S0", "S1", "K1", "K2"), (), [
        _s("+S1", "K1 !K2", "Önce yalnız K1 çekmeli"), _s("-S1", "K1", "K1 mühürlenmeli"),
        _s(3, "K1 !K2", "5 saniye dolmadan K2 çekmemeli"), _s(3, "K1 K2", "5 saniye sonra K2 çekmeli")] + STOP),
    ("Yıldız-üçgen", "S1: K1+K3 (yıldız), 5 sn sonra K1+K2 (üçgen). S0 durdursun. K2 ile K3 birlikte çekmesin.",
     ("S0", "S1", "K1", "K2", "K3"), ("K2", "K3"), [
        _s("+S1", "K1 K3 !K2", "Kalkışta K1 ve K3 (yıldız) çekmeli"), _s("-S1", "K1 K3", "Yıldız mühürlenmeli"),
        _s(3, "K1 K3 !K2", "5 saniye dolmadan üçgene geçmemeli"), _s(3, "K1 K2 !K3", "5 saniye sonra K2 (üçgen) çekmeli, K3 bırakmalı")] + STOP),
]


def check(project, task):
    """(başarılı mı, satırlar) döndürür."""
    _, _, tags, never, steps = task
    project = {**project, "pages": [{**p, "items": [{**i, "fault": ""} for i in p["items"]]} for p in project["pages"]]}
    sim = make_simulator(project)
    missing = [t for t in tags if not any(c.tag == t for c in sim.comps)]
    if missing:
        return False, ["✗ Bu etiketlerle eleman bulunamadı: " + ", ".join(missing)]
    on = lambda tag: any(sim.st[c.id].get("on") for c in sim.comps if c.tag == tag and c.type == "COIL")
    lines, both = [], False

    def run(seconds):
        nonlocal both
        for _ in range(int(seconds / 0.05)):
            sim.step(0.05)
            both = both or (bool(never) and all(on(t) for t in never))

    run(0.2)
    for action, expect, text in steps:
        if isinstance(action, str):
            sim.set_pressed(action[1:], action[0] == "+")
            run(0.4)
        else:
            run(action)
        if sim.fault:
            return False, lines + [f"✗ Kısa devre ya da devre hatası: {sim.fault}"]
        wrong = [f"{e.lstrip('!')} {'çekti' if e.startswith('!') else 'çekmedi'}"
                 for e in expect if on(e.lstrip("!")) == e.startswith("!")]
        if wrong:
            return False, lines + [f"✗ {text} — {', '.join(wrong)}"]
        lines.append(f"✓ {text}")
    if both:
        return False, lines + [f"✗ {never[0]} ile {never[1]} aynı anda çekti; elektriksel kilitleme ekle"]
    return True, lines


class GorevPaneli(QDockWidget):
    def __init__(self, main):
        super().__init__("Görev / Sınav", main)
        body = QWidget()
        box = QVBoxLayout(body)
        self.task, self.info, self.result = QComboBox(), QLabel(), QTextBrowser()
        self.info.setWordWrap(True)
        self.task.addItems([t[0] for t in TASKS])
        self.task.currentIndexChanged.connect(self._show)
        button = QPushButton("Devremi Kontrol Et")
        button.clicked.connect(lambda: self.run(main))
        for w in (self.task, self.info, button, self.result):
            box.addWidget(w)
        self.setWidget(body)
        self._show(0)

    def _show(self, i):
        self.info.setText(TASKS[i][1] + "\nEtiketler: " + ", ".join(TASKS[i][2]))
        self.result.clear()

    def run(self, main):
        try:
            ok, lines = check(main.project_data(), TASKS[self.task.currentIndex()])
        except Exception as exc:   # hatalı çizim paneli düşürmesin
            ok, lines = False, [f"✗ Devre sınanamadı: {exc}"]
        self.result.setPlainText("\n".join(lines + ["", "GÖREV TAMAM ✓" if ok else "Düzeltip tekrar dene."]))
