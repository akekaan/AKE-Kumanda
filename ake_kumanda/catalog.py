"""Bileşen kataloğu ve geometri yardımcıları (Qt'den bağımsız, test edilebilir)."""

GRID = 20
WIRES = ("WIRE_H", "WIRE_V")
CONTACTS = ("NO_CONTACT", "NC_CONTACT")
# tür -> (normal durum, davranış)
OPERATORS = {"BTN_NO": ("NO", "momentary"), "BTN_NC": ("NC", "momentary"),
             "SWITCH": ("NO", "toggle"), "ESTOP": ("NC", "latch"),
             # Sınır anahtarı: hareketli parça basılı tutar -> tıkla = bas, tekrar tıkla = bırak (toggle)
             "LIMIT": ("NO", "toggle"), "LIMIT_NC": ("NC", "toggle"), "SENSOR": ("NO", "toggle"),
             # Çift yollu (jog) buton: 1 NC + 1 NO, tek gövde
             "JOG": ("NO", "momentary"),
             # 3 kutuplu ana şalter / ayırıcı
             "SWITCH3": ("NO", "toggle")}
PROTECT1 = ("FUSE", "MCB")
PROTECT3 = ("MCB3", "THERMAL", "FUSE3")
COILS = ("COIL", "TIMER", "COUNTER", "COUNTER_RST", "SOLENOID")
LOADS1 = COILS + ("LAMP", "BUZZER", "MOTOR")
POLES = (("1", "2"), ("3", "4"), ("5", "6"))
WINDINGS = (("U1", "U2"), ("V1", "V2"), ("W1", "W2"))

PROP_DEFAULTS = dict(timer_value=5.0, timer_mode="TON", v_rated=230.0, power=5.0,
                     rating=10.0, preset=5, conn="delta", fault="")
PROP_KEYS = ("tag", "length", "rot") + tuple(PROP_DEFAULTS)

# (Türkçe, İngilizce)
CATS = [("Kablolama", "Wiring"), ("Kontaklar", "Contacts"), ("Kumanda Elemanları", "Control Devices"),
        ("Koruma", "Protection"), ("Yükler", "Loads"), ("Güç Devresi", "Power Circuit")]

FAULT_LABELS = {
    "stuck_closed": ("Kontak yapıştı", "Contact welded"),
    "stuck_open": ("Kontak açık kaldı", "Contact stuck open"),
    "open": ("Kopuk / yanık", "Open / burnt"),
    "short": ("Kısa devre (iç)", "Internal short"),
    "overload": ("Mekanik aşırı yük", "Mechanical overload"),
    "broken": ("Kopuk kablo", "Broken wire"),
}


class Spec:
    def __init__(self, type, tr, en, cat, kind, w=60, h=60, terms=None, tl=None,
                 prefix="", rot=True, **defaults):
        self.type, self.tr, self.en, self.cat, self.kind = type, tr, en, cat, kind
        self.w, self.h = w, h
        self.terms = terms or {}
        self.tl = tl or {}
        self.prefix, self.rot = prefix, rot
        self.defaults = defaults


SPECS = {}


def _two(a, b):
    return {"1": (0, 20), "2": (60, 20)}, {"1": a, "2": b}


def _add(type, tr, en, cat, kind, l=("1", "2"), **kw):
    if "terms" not in kw and kind not in ("wire",):
        kw["terms"], kw["tl"] = _two(*l)
    SPECS[type] = Spec(type, tr, en, cat, kind, **kw)


_TOP = {"1": (20, 0), "3": (60, 0), "5": (100, 0)}
_BOT = {"2": (20, 80), "4": (60, 80), "6": (100, 80)}
_P3 = dict(_TOP, **_BOT)

_add("WIRE_H", "Yatay Kablo", "Horizontal Wire", 0, "wire")
_add("WIRE_V", "Dikey Kablo", "Vertical Wire", 0, "wire")
_add("NODE", "Bağlantı Düğümü", "Junction", 0, "node", w=40, h=40, terms={"1": (20, 20)}, rot=False)
_add("NO_CONTACT", "Açık Kontak (NO)", "NO Contact", 1, "contact", ("13", "14"), prefix="K")
_add("NC_CONTACT", "Kapalı Kontak (NC)", "NC Contact", 1, "contact", ("21", "22"), prefix="K")
_add("BTN_NO", "Açık Buton (NO)", "NO Push Button", 2, "operator", ("3", "4"), prefix="S")
_add("BTN_NC", "Kapalı Buton (NC)", "NC Push Button", 2, "operator", ("1", "2"), prefix="S")
_add("SWITCH", "Mandallı Anahtar", "Toggle Switch", 2, "operator", ("3", "4"), prefix="Q")
_add("ESTOP", "Acil Stop (Mantar)", "Emergency Stop", 2, "operator", ("1", "2"), prefix="S")
_add("LIMIT", "Sınır Anahtarı (Limit Switch) NO", "Limit Switch NO", 2, "operator", ("13", "14"), prefix="B")
_add("LIMIT_NC", "Sınır Anahtarı (Limit Switch) NC", "Limit Switch NC", 2, "operator", ("11", "12"), prefix="B")
_JOG = {"1": (0, 20), "2": (60, 20), "3": (0, 60), "4": (60, 60)}
_add("JOG", "Çift Yollu Buton (Jog) NC+NO", "Double Push Button (Jog) NC+NO", 2, "operator2", w=60, h=80,
     terms=_JOG, tl={k: k for k in _JOG}, prefix="S", rot=False)
_add("SENSOR", "Sensör (Endüktif)", "Proximity Sensor", 2, "operator", ("1", "2"), prefix="B")
_add("FUSE", "Sigorta", "Fuse", 3, "protect", prefix="F", rating=2.0)
_add("MCB", "Otomatik Sigorta (1P)", "Circuit Breaker (1P)", 3, "protect", prefix="Q", rating=10.0)
_add("MCB3", "Otomatik Sigorta (3P)", "Circuit Breaker (3P)", 3, "protect3", w=120, h=80,
     terms=_P3, tl={k: k for k in _P3}, prefix="Q", rot=False, rating=10.0)
_add("THERMAL", "Termik Röle (3P)", "Thermal Overload (3P)", 3, "thermal", w=120, h=80,
     terms=_P3, tl={k: k for k in _P3}, prefix="F", rot=False, rating=2.5)
_add("FUSE3", "Sigorta (3P)", "Fuse (3P)", 3, "protect3", w=120, h=80,
     terms=_P3, tl={k: k for k in _P3}, prefix="F", rot=False, rating=6.0)
_add("COIL", "Röle / Kontaktör Bobini", "Relay / Contactor Coil", 4, "load", ("A1", "A2"), prefix="K", power=5.0)
_add("TIMER", "Zaman Rölesi", "Timer Relay", 4, "load", ("A1", "A2"), prefix="T", power=3.0)
_add("COUNTER", "Sayaç", "Counter", 4, "load", ("A1", "A2"), prefix="C", power=2.0)
_add("COUNTER_RST", "Sayaç Sıfırlama Bobini", "Counter Reset Coil", 4, "load", ("R1", "R2"), prefix="C", power=2.0)
_add("SOLENOID", "Solenoid Valf", "Solenoid Valve", 4, "load", ("A1", "A2"), prefix="Y", power=8.0)
_add("LAMP", "Sinyal Lambası", "Signal Lamp", 4, "load", ("X1", "X2"), prefix="H", power=5.0)
_add("BUZZER", "Buzzer", "Buzzer", 4, "load", ("X1", "X2"), prefix="H", power=3.0)
_add("MOTOR", "Motor (1~)", "Motor (1~)", 4, "load", ("U", "V"), prefix="M", power=250.0)
_add("POWER_K", "Kontaktör Ana Kontakları (3P)", "Contactor Main Contacts (3P)", 5, "poles",
     w=120, h=80, terms=_P3, tl={k: k for k in _P3}, prefix="K", rot=False)
_MT = {"U1": (20, 0), "V1": (60, 0), "W1": (100, 0), "W2": (20, 80), "U2": (60, 80), "V2": (100, 80)}
_add("SWITCH3", "Ana Şalter / Ayırıcı (3P)", "Main Switch / Isolator (3P)", 5, "operator3", w=120, h=80,
     terms=_P3, tl={k: k for k in _P3}, prefix="Q", rot=False)
_add("MOTOR3", "Motor (3~)", "Motor (3~)", 5, "motor3", w=120, h=80, terms=_MT,
     tl={k: k for k in _MT}, prefix="M", rot=False, v_rated=400.0, power=1500.0, conn="delta")


def label(sp, lang="tr"):
    return sp.tr if lang == "tr" else sp.en


def rot_pt(x, y, r, cx=30, cy=30):
    """(x, y) noktasını (cx, cy) çevresinde r*90 derece saat yönünde döndürür."""
    for _ in range(r % 4):
        x, y = cx - (y - cy), cy + (x - cx)
    return x, y


def terminals(t, x, y, rot=0, length=60):
    """Bileşenin uç noktalarının sahne koordinatları: {uç adı: (x, y)}."""
    if t == "WIRE_H":
        return {"1": (x, y + 20), "2": (x + length, y + 20)}
    if t == "WIRE_V":
        return {"1": (x + 20, y), "2": (x + 20, y + length)}
    sp = SPECS[t]
    out = {}
    for n, (tx, ty) in sp.terms.items():
        if sp.rot and rot:
            tx, ty = rot_pt(tx, ty, rot)
        out[n] = (x + tx, y + ty)
    return out


def interior_points(t, x, y, length):
    if t == "WIRE_H":
        return [(x + k, y + 20) for k in range(GRID, length, GRID)]
    if t == "WIRE_V":
        return [(x + 20, y + k) for k in range(GRID, length, GRID)]
    return []


def fault_options(t):
    if t in WIRES:
        return ["broken"]
    if t in CONTACTS or t in OPERATORS or t == "POWER_K":
        return ["stuck_closed", "stuck_open"]
    if t in ("MOTOR", "MOTOR3"):
        return ["open", "short", "overload"]
    if t in LOADS1:
        return ["open", "short"]
    return []
