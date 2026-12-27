"""AKE Kumanda - proje dosyası, sürüm göçü, besleme ön ayarları ve BOM/bağlantı listesi (Qt'den bağımsız)."""
import csv
import json
import math
import os
import tempfile
from .catalog import SPECS, WIRES, PROP_DEFAULTS, OPERATORS
from .engine import Simulator, Bar, Comp

VERSION = 4
BAR_TOP = 40
SUPPLIES = {"AC1": "1~ 230 V AC (L - N)", "DC24": "24 V DC (+ / 0 V)",
            "AC3": "3~ 400 V güç + 230 V kumanda"}


def _bar(name, orient, pos, start, end, v, kind="AC", color="#e74c3c"):
    return {"name": name, "orient": orient, "pos": pos, "start": start, "end": end,
            "v": list(v), "kind": kind, "color": color}


def _ph(deg):
    return [round(230 * math.cos(math.radians(deg)), 6), round(230 * math.sin(math.radians(deg)), 6)]


def preset_bars(kind, W=860, H=1000):
    if kind == "DC24":
        return [_bar("+24V", "V", 20, BAR_TOP, H - 20, [24, 0], "DC", "#e74c3c"),
                _bar("0V", "V", W - 20, BAR_TOP, H - 20, [0, 0], "DC", "#2980b9")]
    if kind == "AC3":
        cl = W - 380
        return [_bar("L1", "H", 60, 60, 300, _ph(0), "AC", "#c0392b"),
                _bar("L2", "H", 80, 60, 300, _ph(-120), "AC", "#b7950b"),
                _bar("L3", "H", 100, 60, 300, _ph(120), "AC", "#8e44ad"),
                _bar("L", "V", cl, 140, H - 20, _ph(0), "AC", "#e74c3c"),
                _bar("N", "V", W - 20, 140, H - 20, [0, 0], "AC", "#2980b9")]
    return [_bar("L (FAZ)", "V", 20, BAR_TOP, H - 20, [230, 0], "AC", "#e74c3c"),
            _bar("N (NÖTR)", "V", W - 20, BAR_TOP, H - 20, [0, 0], "AC", "#2980b9")]


def new_page(name="Sayfa 1", supply="AC1", W=860, H=1000):
    return {"name": name, "width": W, "height": H, "supply": supply,
            "bars": preset_bars(supply, W, H), "items": []}


def new_meta():
    return {"title": "Kumanda Devresi", "drawn": "", "checked": "", "date": "", "rev": "A", "company": ""}


def new_project(supply="AC1"):
    return {"version": VERSION, "meta": new_meta(), "pages": [new_page("Sayfa 1", supply)]}


def migrate(data):
    """Eski .ake dosyalarını (v1 liste, v2/v3 tek sayfa) güncel biçime çevirir."""
    if isinstance(data, list):
        data = {"version": 1, "items": data}
    if not isinstance(data, dict):
        raise ValueError("Geçersiz proje dosyası")
    if "pages" in data:
        data.setdefault("meta", new_meta())
        data["version"] = VERSION
        return data
    old = data.get("bars") or {"width": 800, "height": 1020, "l_x": 100, "n_x": 700,
                               "l_name": "L (FAZ)", "n_name": "N (NÖTR)"}
    W, H = int(old.get("width", 800)), int(old.get("height", 1020))
    bars = [_bar(old.get("l_name", "L (FAZ)"), "V", int(old["l_x"]), BAR_TOP, H - 20, [230, 0], "AC", "#e74c3c"),
            _bar(old.get("n_name", "N (NÖTR)"), "V", int(old["n_x"]), BAR_TOP, H - 20, [0, 0], "AC", "#2980b9")]
    items = []
    for d in data.get("items", []):
        d = dict(d)
        if "tag" not in d and "custom_tag" in d:
            d["tag"] = d.pop("custom_tag")
        items.append(d)
    return {"version": VERSION, "meta": new_meta(),
            "pages": [{"name": "Sayfa 1", "width": W, "height": H, "supply": "custom", "bars": bars,
                       "items": items}]}


def check_project(data):
    for pg in data["pages"]:
        for d in pg["items"]:
            if d["type"] not in SPECS:
                raise ValueError(f"Bilinmeyen bileşen türü: {d['type']}")
            int(d["x"]); int(d["y"])


def to_engine_pages(project):
    """Proje sözlüğünden Simulator için sayfa listesi üretir. (pages, [(sayfa, öğe no)])"""
    pages, refs, cid = [], [], 0
    for pi, pg in enumerate(project["pages"]):
        bars = [Bar(pi, b["name"], b["orient"], b["pos"], b["start"], b["end"], complex(*b["v"]),
                    b.get("kind", "AC"), b.get("color", "#e74c3c")) for b in pg["bars"]]
        comps = []
        for ii, d in enumerate(pg["items"]):
            props = {k: d[k] for k in PROP_DEFAULTS if k in d}
            comps.append(Comp(cid, d["type"], d.get("tag", ""), pi, int(d["x"]), int(d["y"]),
                              int(d.get("rot", 0)), int(d.get("length", 60)), **props))
            refs.append((pi, ii))
            cid += 1
        pages.append({"bars": bars, "comps": comps})
    return pages, refs


def make_simulator(project):
    return Simulator(to_engine_pages(project)[0])


# ------------------------------------------------------------------ BOM / bağlantı listesi
def _values(d):
    t = d["type"]
    g = lambda k: d.get(k, SPECS[t].defaults.get(k, PROP_DEFAULTS[k]))
    if t == "TIMER":
        return f"{g('timer_mode')} {float(g('timer_value')):g} s, {float(g('v_rated')):g} V"
    if t == "COUNTER":
        return f"Ön ayar {int(g('preset'))}, {float(g('v_rated')):g} V"
    if t in ("FUSE", "FUSE3", "MCB", "MCB3", "THERMAL"):
        return f"{float(g('rating')):g} A"
    if t == "MOTOR3":
        return f"{float(g('v_rated')):g} V, {float(g('power')):g} W"
    if SPECS[t].kind == "load":
        return f"{float(g('v_rated')):g} V, {float(g('power')):g} W"
    return ""


def bom_rows(project, lang="tr"):
    groups = {}
    for pi, pg in enumerate(project["pages"]):
        for d in pg["items"]:
            t = d["type"]
            if t in WIRES or t == "NODE":
                continue
            g = groups.setdefault((t, _values(d)), {"qty": 0, "tags": [], "pages": set()})
            g["qty"] += 1
            g["tags"].append(d.get("tag", ""))
            g["pages"].add(pi + 1)
    rows = []
    for (t, val), g in sorted(groups.items(), key=lambda kv: (SPECS[kv[0][0]].cat, kv[0][0])):
        sp = SPECS[t]
        rows.append([sp.tr if lang == "tr" else sp.en, val, g["qty"], ", ".join(sorted(x for x in g["tags"] if x)),
                     ", ".join(str(p) for p in sorted(g["pages"]))])
    return rows


BOM_HEADER = ["Eleman", "Değerler", "Adet", "Etiketler", "Sayfa"]


def netlist_rows(project):
    rows = []
    for name, members in make_simulator(project).netlist():
        for page, tag, term in members:
            rows.append([name, page, tag, term])
    return rows


NET_HEADER = ["Bağlantı", "Sayfa", "Eleman", "Uç"]


def write_csv(path, header, rows):
    # Excel'de Türkçe karakterler ve ';' ayırıcı sorunsuz açılsın diye utf-8-sig
    with open(path, "w", newline="", encoding="utf-8-sig") as f:
        w = csv.writer(f, delimiter=";")
        w.writerow(header)
        w.writerows(rows)


# ------------------------------------------------------------------ güvenli kayıt
def _json_default(o):
    """JSON'a çevrilemeyen değerler (numpy, küme, karmaşık sayı...) için son çare."""
    if hasattr(o, "item"):
        return o.item()
    if isinstance(o, (set, tuple)):
        return list(o)
    if isinstance(o, complex):
        return [o.real, o.imag]
    try:
        return float(o)
    except (TypeError, ValueError):
        return str(o)


def save_json_atomic(path, data):
    """Önce bellekte üretir ve doğrular, sonra geçici dosyaya yazıp yerine taşır.
    Hata olursa eski dosya bozulmaz. Hata durumunda istisna fırlatır."""
    text = json.dumps(data, ensure_ascii=False, indent=1, default=_json_default)
    json.loads(text)
    folder = os.path.dirname(os.path.abspath(path))
    fd, tmp = tempfile.mkstemp(prefix=".ake_", suffix=".tmp", dir=folder)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as f:
            f.write(text)
        mask = os.umask(0)
        os.umask(mask)
        os.chmod(tmp, 0o666 & ~mask)
        os.replace(tmp, path)
    except BaseException:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def recent_list(value):
    """QSettings tek elemanlı listeyi düz metin (str) döndürebilir; her durumda liste yap."""
    if not value:
        return []
    if isinstance(value, str):
        return [value]
    return [str(v) for v in value if v]


def push_recent(value, path, limit=8):
    return [path] + [p for p in recent_list(value) if p != path][:limit - 1]
