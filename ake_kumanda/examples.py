"""Hazır örnek devreler (proje sözlüğü üretir; Qt'den bağımsız, test edilebilir)."""
from .project import new_project, new_page


class Builder:
    def __init__(self, supply="AC1", name="Sayfa 1"):
        self.proj = new_project()
        self.page = new_page(name, supply)
        self.proj["pages"] = [self.page]
        self.items = self.page["items"]

    def at(self, t, x, y, tag="", **p):
        d = dict(type=t, tag=tag, x=x, y=y, rot=0, length=60)
        d.update(p)
        self.items.append(d)

    def put(self, t, x, ly, tag="", **p):          # iki uçlu parça, hat y = ly
        self.at(t, x, ly - 20, tag, **p)

    def hw(self, x1, x2, ly):
        self.at("WIRE_H", x1, ly - 20, length=x2 - x1)

    def vw(self, x, y1, y2):
        self.at("WIRE_V", x - 20, y1, length=y2 - y1)


def ex1():
    b = Builder("AC1"); a, z = 20, 780
    b.put("BTN_NC", a, 120, "S0"); b.put("BTN_NO", a + 60, 120, "S1")
    b.hw(a + 120, z, 120); b.put("COIL", z, 120, "K1")
    b.put("NO_CONTACT", a + 60, 220, "K1"); b.vw(a + 60, 120, 220); b.vw(a + 120, 120, 220)
    b.put("NO_CONTACT", a, 340, "K1"); b.hw(a + 60, z, 340); b.put("LAMP", z, 340, "H1")
    b.put("NO_CONTACT", a, 440, "K1"); b.hw(a + 60, z, 440); b.put("MOTOR", z, 440, "M1")
    return b.proj


def ex2():
    b = Builder("AC1"); a, z = 20, 780
    b.put("SWITCH", a, 120, "Q1"); b.hw(a + 60, z, 120); b.put("TIMER", z, 120, "T1", timer_value=3.0)
    b.put("NO_CONTACT", a, 240, "T1"); b.hw(a + 60, z, 240); b.put("LAMP", z, 240, "H1")
    b.put("SWITCH", a, 360, "Q1"); b.put("NC_CONTACT", a + 60, 360, "T1"); b.hw(a + 120, z, 360); b.put("LAMP", z, 360, "H2")
    return b.proj


def ex3():
    b = Builder("AC1"); a, z = 20, 780
    b.put("BTN_NC", a, 120, "S0"); b.put("BTN_NO", a + 60, 120, "S1")
    b.put("NC_CONTACT", a + 120, 120, "K2"); b.hw(a + 180, z, 120); b.put("COIL", z, 120, "K1")
    b.put("NO_CONTACT", a + 60, 220, "K1"); b.vw(a + 60, 120, 220); b.vw(a + 120, 120, 220)
    b.put("BTN_NC", a, 340, "S0"); b.put("BTN_NO", a + 60, 340, "S2")
    b.put("NC_CONTACT", a + 120, 340, "K1"); b.hw(a + 180, z, 340); b.put("COIL", z, 340, "K2")
    b.put("NO_CONTACT", a + 60, 440, "K2"); b.vw(a + 60, 340, 440); b.vw(a + 120, 340, 440)
    b.put("NO_CONTACT", a, 560, "K1"); b.hw(a + 60, z, 560); b.put("LAMP", z, 560, "H1")
    b.put("NO_CONTACT", a, 660, "K2"); b.hw(a + 60, z, 660); b.put("LAMP", z, 660, "H2")
    return b.proj


def _power_top(b):
    """Besleme barlarından MCB, kontaktör ve termik röleye kadar ortak güç hattı."""
    b.vw(140, 60, 140); b.vw(180, 80, 140); b.vw(220, 100, 140)
    b.at("MCB3", 120, 140, "Q1", rating=10.0)
    b.at("POWER_K", 120, 260, "K1")
    b.at("THERMAL", 120, 360, "F1", rating=2.5)
    for x in (140, 180, 220):
        b.vw(x, 220, 260); b.vw(x, 340, 360)


def _control_start(b):
    b.put("BTN_NC", 480, 180, "S0"); b.put("BTN_NO", 540, 180, "S1"); b.put("NC_CONTACT", 600, 180, "F1")
    b.hw(660, 780, 180); b.put("COIL", 780, 180, "K1")
    b.put("NO_CONTACT", 540, 260, "K1"); b.vw(540, 180, 260); b.vw(600, 180, 260)


def ex4():
    """3~ direkt yol verme (güç + kumanda)."""
    b = Builder("AC3")
    _power_top(b)
    for x in (140, 180, 220):
        b.vw(x, 440, 540)
    b.at("MOTOR3", 120, 540, "M1", conn="delta")
    _control_start(b)
    b.put("NO_CONTACT", 480, 360, "K1"); b.hw(540, 780, 360); b.put("LAMP", 780, 360, "H1")
    return b.proj


def ex5():
    """Yıldız-üçgen yol verme (güç + kumanda)."""
    b = Builder("AC3")
    _power_top(b)
    for x in (140, 180, 220):
        b.vw(x, 440, 540)
    b.at("MOTOR3", 120, 540, "M1", conn="open")
    b.hw(140, 320, 480); b.hw(180, 360, 500); b.hw(220, 400, 520)          # üçgen kontaktörüne besleme
    b.vw(320, 480, 540); b.vw(360, 500, 540); b.vw(400, 520, 540)
    b.at("POWER_K", 300, 540, "K2")                                         # üçgen
    b.vw(320, 620, 640); b.vw(360, 620, 660); b.vw(400, 620, 680)
    b.hw(140, 320, 640); b.hw(180, 360, 660); b.hw(220, 400, 680)
    for x in (140, 180, 220):
        b.vw(x, 620, 720)
    b.at("POWER_K", 120, 720, "K3")                                         # yıldız
    b.hw(140, 220, 800)
    _control_start(b)
    b.put("NO_CONTACT", 480, 360, "K1"); b.put("NC_CONTACT", 540, 360, "K2"); b.hw(600, 780, 360)
    b.put("TIMER", 780, 360, "T1", timer_value=5.0)
    b.vw(600, 360, 440); b.put("NC_CONTACT", 600, 440, "T1"); b.hw(660, 780, 440); b.put("COIL", 780, 440, "K3")
    b.put("NO_CONTACT", 480, 560, "K1"); b.put("NO_CONTACT", 540, 560, "T1"); b.put("NC_CONTACT", 600, 560, "K3")
    b.hw(660, 780, 560); b.put("COIL", 780, 560, "K2")
    b.put("NO_CONTACT", 540, 640, "K2"); b.vw(540, 560, 640); b.vw(600, 560, 640)
    b.put("NO_CONTACT", 480, 740, "K3"); b.hw(540, 780, 740); b.put("LAMP", 780, 740, "H1")
    b.put("NO_CONTACT", 480, 820, "K2"); b.hw(540, 780, 820); b.put("LAMP", 780, 820, "H2")
    return b.proj


def ex6():
    """3~ direkt yol, İKİ SAYFA: 1. sayfa güç devresi (3~ 400 V), 2. sayfa kumanda (1~ 230 V).
    Sayfalar etiketlerle (K1, F1) haberleşir."""
    g = Builder("AC3", "Güç devresi (3~)")
    _power_top(g)
    for x in (140, 180, 220):
        g.vw(x, 440, 540)
    g.at("MOTOR3", 120, 540, "M1", conn="delta")
    c = Builder("AC1", "Kumanda devresi (230 V)")
    a, z = 20, 780
    c.put("BTN_NC", a, 120, "S0"); c.put("BTN_NO", a + 60, 120, "S1"); c.put("NC_CONTACT", a + 120, 120, "F1")
    c.hw(a + 180, z, 120); c.put("COIL", z, 120, "K1")
    c.put("NO_CONTACT", a + 60, 220, "K1"); c.vw(a + 60, 120, 220); c.vw(a + 120, 120, 220)
    c.put("NO_CONTACT", a, 340, "K1"); c.hw(a + 60, z, 340); c.put("LAMP", z, 340, "H1")
    g.proj["pages"] = [g.page, c.page]
    return g.proj


def ex7():
    """Jog (çift yollu) butonlu start-stop: S1 mühürler, S2 (jog) basılı tutulduğu sürece çalıştırır."""
    b = Builder("AC1"); a, z = 20, 780
    b.put("BTN_NC", a, 120, "S0"); b.put("BTN_NO", a + 60, 120, "S1")
    b.hw(a + 120, z, 120); b.put("COIL", z, 120, "K1")
    b.put("NO_CONTACT", a + 60, 220, "K1")               # mühür kolu: K1 NO -> jog NC
    b.vw(a + 60, 120, 260)
    b.hw(a + 120, a + 180, 220)
    b.hw(a + 60, a + 180, 260)                           # jog NO kolu
    b.at("JOG", a + 180, 200, "S2")                      # NC satırı y=220, NO satırı y=260
    b.vw(a + 240, 120, 260)
    b.put("NO_CONTACT", a, 380, "K1"); b.hw(a + 60, z, 380); b.put("LAMP", z, 380, "H1")
    b.put("NO_CONTACT", a, 480, "K1"); b.hw(a + 60, z, 480); b.put("MOTOR", z, 480, "M1")
    return b.proj


EXAMPLES = [("1) Start-Stop Mühürleme + Lamba + Motor", "1) Start-Stop Latching + Lamp + Motor", ex1),
            ("2) Gecikmeli Çalışma (TON)", "2) On-Delay Lamp (TON)", ex2),
            ("3) Ters-Düz Yol Kumandası (Kilitlemeli)", "3) Forward/Reverse Control (Interlocked)", ex3),
            ("4) 3~ Direkt Yol Verme (Güç + Kumanda)", "4) 3~ DOL Starter (Power + Control)", ex4),
            ("5) Yıldız-Üçgen Yol Verme (Güç + Kumanda)", "5) Star-Delta Starter (Power + Control)", ex5),
            ("6) 3~ Direkt Yol - İki Sayfa (Güç 3~ + Kumanda 1~)", "6) 3~ DOL - Two Pages (3~ Power + 1~ Control)", ex6),
            ("7) Jog (Çift Yollu) Butonlu Start-Stop", "7) Start-Stop with Jog Button", ex7)]
