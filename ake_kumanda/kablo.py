"""Pano montajı: kablo numaraları, klemens sırası ve montaj listesi."""
from .catalog import CONTACTS, SPECS, WIRES
from .project import make_simulator

HEADER = ["Kablo No", "Sayfa", "Nereden", "Nereye"]


def wiring(project):
    """project_data() sözlüğünden (satırlar, sayfa etiketleri, klemensler) üretir."""
    # arızalar numaraları değiştirmesin (alıştırmada arızanın yeri belli olur)
    project = {**project, "pages": [{**p, "items": [{**i, "fault": ""} for i in p["items"]]} for p in project["pages"]]}
    sim = make_simulator(project)
    devices = sorted((c for c in sim.comps if c.type not in WIRES and c.type != "NODE"),
                     key=lambda c: (c.page, c.y, c.x))
    count, pins, nets = {}, {}, {}
    for c in devices:
        tl = dict(SPECS[c.type].tl)
        if c.type in CONTACTS and c.tag:  # IEC sırası: 13-14, 23-24; kapalı kontak x1-x2
            n = count[c.tag] = count.get(c.tag, 0) + 1
            a, b = ("3", "4") if c.type == "NO_CONTACT" else ("1", "2")
            tl = {"1": f"{n}{a}", "2": f"{n}{b}"}
        pins[c.id] = tl
        for n, (x, y) in c.pts.items():
            nets.setdefault(c.nets[n], []).append((c.page, y, x, f"{c.tag or c.type}:{tl.get(n, n)}"))
    bars = {sim.bar_net[i]: b.name for i, b in enumerate(sim.bars)}
    used = sorted((k for k, m in nets.items() if len(m) > 1 or k in bars), key=lambda k: min(nets[k]))
    names, rows, number = {}, [], 0
    for k in used:
        if k in bars:
            names[k] = bars[k]
        else:
            number += 1
            names[k] = str(number)
        chain = sorted(nets[k])
        if k in bars:  # baradan ilk uca
            rows.append([names[k], chain[0][0] + 1, bars[k], chain[0][3]])
        rows += [[names[k], a[0] + 1, a[3], b[3]] for a, b in zip(chain, chain[1:])]
    labels, done = {}, set()
    wires = sorted((c for c in sim.comps if c.type in WIRES), key=lambda c: -c.length)
    for w in wires:
        k = w.nets["1"]
        w.no = names.get(k, "")
        if k in names and (w.length >= 40 or k not in done):
            (x1, y1), (x2, y2) = w.pts["1"], w.pts["2"]
            labels.setdefault(w.page, []).append(((x1 + x2) / 2, (y1 + y2) / 2, names[k]))
            done.add(k)
    for k in used:  # kablo çizilmeden bitişik bağlanan uçlar
        if k not in done and k not in bars:
            page, y, x, _ = min(nets[k])
            labels.setdefault(page, []).append((x, y, names[k]))
    return rows, labels, pins, sim
