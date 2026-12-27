"""AKE Kumanda - simülasyon motoru.

Qt'den bağımsızdır. Devre; baralar (sabit potansiyel), kablolar (ideal iletken),
kontaklar (ideal anahtar) ve yükler/koruma elemanlarından (direnç) oluşur.
Yükler üzerindeki gerilim karmaşık sayılarla (fazör) Düğüm Gerilimleri Yöntemiyle çözülür.
"""
from .catalog import (WIRES, CONTACTS, OPERATORS, PROTECT1, PROTECT3, COILS, LOADS1,
                      POLES, WINDINGS, SPECS, PROP_DEFAULTS, terminals, interior_points)

MAX_ITER = 30
GMIN = 1e-9
R_PROT = 0.01              # koruma elemanı kutup direnci (ohm)
JOG_RECLOSE = 0.06         # jog butonu bırakılınca NC kontağın tekrar kapanma gecikmesi (s): önce röle düşer
OVERLOAD_K = 6.25          # mekanik aşırı yükte direnç bölünür (akım x2.5)
# tür -> (ısınma eşiği, ani açma katı)
HEAT = {"FUSE": (40.0, 8.0), "MCB": (100.0, 5.0), "MCB3": (100.0, 5.0), "THERMAL": (150.0, None), "FUSE3": (40.0, 8.0)}


class Bar:
    def __init__(self, page, name, orient, pos, start, end, v, kind="AC", color="#e74c3c"):
        self.page, self.name, self.orient = page, name, orient
        self.pos, self.start, self.end = pos, start, end
        self.v, self.kind, self.color = complex(v), kind, color

    def hit(self, x, y):
        if self.orient == "V":
            return x == self.pos and self.start <= y <= self.end
        return y == self.pos and self.start <= x <= self.end


class Comp:
    def __init__(self, id, type, tag, page, x, y, rot=0, length=60, **props):
        self.id, self.type, self.tag, self.page = id, type, tag, page
        self.x, self.y, self.rot, self.length = x, y, rot, length
        self.p = dict(PROP_DEFAULTS)
        self.p.update(SPECS[type].defaults)
        self.p.update({k: v for k, v in props.items() if k in PROP_DEFAULTS})
        self.pts, self.keys, self.nets = {}, {}, {}


class DSU:
    def __init__(self):
        self.p = {}

    def add(self, a):
        self.p.setdefault(a, a)

    def find(self, a):
        self.add(a)
        r = a
        while self.p[r] != r:
            r = self.p[r]
        while self.p[a] != r:
            self.p[a], a = r, self.p[a]
        return r

    def union(self, a, b):
        ra, rb = self.find(a), self.find(b)
        if ra != rb:
            self.p[ra] = rb


def _gauss(A, b):
    n = len(b)
    for i in range(n):
        p = max(range(i, n), key=lambda r: abs(A[r][i]))
        if abs(A[p][i]) < 1e-30:
            continue
        A[i], A[p] = A[p], A[i]
        b[i], b[p] = b[p], b[i]
        piv = A[i][i]
        Ai = A[i]
        for r in range(i + 1, n):
            f = A[r][i] / piv
            if f != 0:
                Ar = A[r]
                for k in range(i, n):
                    Ar[k] -= f * Ai[k]
                b[r] -= f * b[i]
    x = [0j] * n
    for i in range(n - 1, -1, -1):
        s = b[i] - sum(A[i][k] * x[k] for k in range(i + 1, n))
        x[i] = s / A[i][i] if abs(A[i][i]) > 1e-30 else 0j
    return x


def new_state():
    return dict(on=False, done=False, elapsed=0.0, count=0, burned=False, frac=0.0, v=0.0, i=0.0,
                pressed=False, latched=False, tripped=False, off=False, heat=0.0, closed=False, nc_wait=0.0)


class Simulator:
    def __init__(self, pages):
        """pages: [{"bars": [Bar], "comps": [Comp]}]"""
        self.pages = pages
        self.comps = [c for pg in pages for c in pg["comps"]]
        self.bars = [b for pg in pages for b in pg["bars"]]
        self.by_id = {c.id: c for c in self.comps}
        self.timers = [c for c in self.comps if c.type == "TIMER"]
        self.events = []
        self._build_nets()
        self.reset()

    # ------------------------------------------------------------------ kurulum
    def reset(self):
        self.st = {c.id: new_state() for c in self.comps}
        self.t = 0.0
        self.fault = None
        self.unstable = False
        self.dirty = True
        self.sol = None

    def _event(self, level, msg):
        self.events.append((level, msg))

    def drain_events(self):
        ev, self.events = self.events, []
        return ev

    def _build_nets(self):
        ds = DSU()
        touch, wires = set(), []
        for c in self.comps:
            c.pts = terminals(c.type, c.x, c.y, c.rot, c.length)
            c.keys = {n: (c.page,) + p for n, p in c.pts.items()}
            for k in c.keys.values():
                ds.add(k)
                touch.add(k)
            if c.type in WIRES and c.p["fault"] != "broken":
                ds.union(c.keys["1"], c.keys["2"])
                wires.append(c)
        # Kablo gövdesine değen uç, kabloya bağlanır; çapraz geçen kablolar birleşmez
        for w in wires:
            for ip in interior_points(w.type, w.x, w.y, w.length):
                k = (w.page,) + ip
                if k in touch:
                    ds.union(k, w.keys["1"])
        for gi in range(len(self.bars)):
            ds.add(("bar", gi))
        for k in list(ds.p):
            if k[0] != "bar":
                for gi, b in enumerate(self.bars):
                    if b.page == k[0] and b.hit(k[1], k[2]):
                        ds.union(k, ("bar", gi))
        roots, self.net_of = {}, {}
        for k in list(ds.p):
            self.net_of[k] = roots.setdefault(ds.find(k), len(roots))
        self.nnet = len(roots)
        for c in self.comps:
            c.nets = {n: self.net_of[k] for n, k in c.keys.items()}
        self.bar_net = [self.net_of[("bar", gi)] for gi in range(len(self.bars))]
        self.interior = {}
        for w in wires:
            for ip in interior_points(w.type, w.x, w.y, w.length):
                k = (w.page,) + ip
                self.interior[k] = self.net_of.get(k, w.nets["1"])

    # ------------------------------------------------------------------ mantık
    def _tags(self):
        tags = set()
        for c in self.comps:
            s = self.st[c.id]
            if (c.type == "COIL" and s["on"]) or (c.type in ("TIMER", "COUNTER") and s["done"]) \
                    or (c.type == "THERMAL" and s["tripped"]):
                tags.add(c.tag)
        return tags

    def _closed(self, c, tags):
        f = c.p["fault"]
        if f == "stuck_closed":
            return True
        if f == "stuck_open":
            return False
        t = c.type
        if t == "NO_CONTACT" or t == "POWER_K":
            return c.tag in tags
        if t == "NC_CONTACT":
            return c.tag not in tags
        if t in OPERATORS:
            pr = self.st[c.id]["pressed"]
            return pr if OPERATORS[t][0] == "NO" else not pr
        return True

    def _solve(self, all_closed=False):
        tags = self._tags()
        par = list(range(self.nnet))

        def find(a):
            while par[a] != a:
                par[a] = par[par[a]]
                a = par[a]
            return a

        def uni(a, b):
            ra, rb = find(a), find(b)
            if ra != rb:
                par[ra] = rb

        br = []   # (net_a, net_b, G, comp, k)
        for c in self.comps:
            t, n, st, f = c.type, c.nets, self.st[c.id], c.p["fault"]
            if t in WIRES or t == "NODE":
                continue
            if t == "JOG":                       # NC (1-2) ve NO (3-4) tek gövdede, mekanik bağlı
                if f != "stuck_open":
                    if all_closed or f == "stuck_closed" or (not st["pressed"] and st["nc_wait"] <= 0):
                        uni(n["1"], n["2"])
                    if all_closed or f == "stuck_closed" or st["pressed"]:
                        uni(n["3"], n["4"])
            elif t == "SWITCH3":
                if all_closed or self._closed(c, tags):
                    for a, b in POLES:
                        uni(n[a], n[b])
            elif t in CONTACTS or t in OPERATORS:
                if all_closed or self._closed(c, tags):
                    uni(n["1"], n["2"])
            elif t == "POWER_K":
                if all_closed or self._closed(c, tags):
                    for a, b in POLES:
                        uni(n[a], n[b])
            elif t in PROTECT1:
                if all_closed or not (st["tripped"] or st["off"]):
                    br.append((n["1"], n["2"], 1 / R_PROT, c, 0))
            elif t in PROTECT3:
                if all_closed or not (t in ("MCB3", "FUSE3") and (st["tripped"] or st["off"])):
                    for k, (a, b) in enumerate(POLES):
                        br.append((n[a], n[b], 1 / R_PROT, c, k))
            elif t == "MOTOR3":
                if c.p["conn"] == "delta":
                    uni(n["U1"], n["W2"]); uni(n["V1"], n["U2"]); uni(n["W1"], n["V2"])
                elif c.p["conn"] == "star":
                    uni(n["W2"], n["U2"]); uni(n["U2"], n["V2"])
                if not ((st["burned"] and not all_closed) or f == "open"):
                    r = c.p["v_rated"] ** 2 / max(c.p["power"] / 3, 1e-3)
                    if f == "overload":
                        r /= OVERLOAD_K
                    if f == "short":
                        r = 0.5
                    for k, (a, b) in enumerate(WINDINGS):
                        br.append((n[a], n[b], 1 / max(r, 1e-3), c, k))
            elif t in LOADS1:
                if (st["burned"] and not all_closed) or f == "open":
                    continue
                r = c.p["v_rated"] ** 2 / max(c.p["power"], 1e-3)
                if f == "overload":
                    r /= OVERLOAD_K
                if f == "short":
                    r = 0.5
                br.append((n["1"], n["2"], 1 / max(r, 1e-3), c, 0))

        fixed, short = {}, set()
        for gi, b in enumerate(self.bars):
            r = find(self.bar_net[gi])
            if r in fixed:
                if abs(fixed[r][0] - b.v) > 1e-6:
                    short.add(r)
            else:
                fixed[r] = (b.v, gi)
        sol = dict(find=find, fixed=fixed, short=short, branches=[], cur={}, volt=lambda r: 0j)
        if short:
            return sol

        rb = [(find(a), find(b), g, c, k) for a, b, g, c, k in br]
        unk = {}
        for a, b, _, _, _ in rb:
            for r in (a, b):
                if r not in fixed and r not in unk:
                    unk[r] = len(unk)
        n = len(unk)
        xs = {}
        if n:
            A = [[0j] * n for _ in range(n)]
            rhs = [0j] * n
            for i in range(n):
                A[i][i] += GMIN
            for a, b, g, _, _ in rb:
                for u, o in ((a, b), (b, a)):
                    if u in unk:
                        i = unk[u]
                        A[i][i] += g
                        if o in unk:
                            A[i][unk[o]] -= g
                        elif o in fixed:
                            rhs[i] += g * fixed[o][0]
            sol_x = _gauss(A, rhs)
            xs = {r: sol_x[i] for r, i in unk.items()}

        def volt(r):
            return fixed[r][0] if r in fixed else xs.get(r, 0j)

        sol["volt"] = volt
        cur = sol["cur"]
        for a, b, g, c, k in rb:
            vd = volt(a) - volt(b)
            i = abs(vd) * g
            sol["branches"].append((c, k, vd, i))
            cur[a] = cur.get(a, 0.0) + i
            cur[b] = cur.get(b, 0.0) + i
        return sol

    def _set_on(self, c, new):
        st = self.st[c.id]
        if st["on"] == new:
            return False
        st["on"] = new
        if c.type == "TIMER":
            st["elapsed"] = 0.0
            if c.p["timer_mode"] == "TON":
                if not new:
                    st["done"] = False
            elif new:
                st["done"] = True
        elif c.type == "COUNTER" and new:
            st["count"] += 1
            st["done"] = st["count"] >= c.p["preset"]
        elif c.type == "COUNTER_RST" and new:
            for o in self.comps:
                if o.type == "COUNTER" and o.tag == c.tag:
                    self.st[o.id]["count"] = 0
                    self.st[o.id]["done"] = False
        return True

    def _update_logic(self, sol):
        ch = False
        agg = {}
        for c, k, vd, i in sol["branches"]:
            a = agg.setdefault(c.id, [[], 0.0])
            a[0].append(abs(vd))
            a[1] = max(a[1], i)
        for c in self.comps:
            t, st = c.type, self.st[c.id]
            if t in PROTECT1 or t in PROTECT3:
                i = agg.get(c.id, [[], 0.0])[1]
                st["i"] = i
                lim = HEAT[t][1]
                if lim and not st["tripped"] and i >= lim * c.p["rating"]:
                    st["tripped"] = True
                    self._event("warn", f"{c.tag or t} ani aşırı akımla devreyi açtı ({i:.1f} A)")
                    ch = True
                continue
            if t not in LOADS1 and t != "MOTOR3":
                continue
            vl, i = agg.get(c.id, ([0.0], 0.0))
            v, vr = max(vl), max(c.p["v_rated"], 1e-6)
            st["v"], st["i"] = v, i
            if t in ("LAMP", "BUZZER"):
                frac = min(1.0, (v / vr) ** 2)
                new = frac > 0.04
            elif t == "MOTOR":
                frac = min(1.0, v / vr)
                new = frac >= 0.3
            elif t == "MOTOR3":
                frac = min(1.0, min(vl) / vr)
                new = frac >= 0.3
            else:
                frac = min(1.0, v / vr)
                new = True if v >= 0.8 * vr else (False if v < 0.3 * vr else st["on"])
            if v > 1.3 * vr and not st["burned"]:
                st["burned"] = True
                new, frac = False, 0.0
                self._event("err", f"{c.tag or t} aşırı gerilimden yandı ({v:.0f} V, nominal {vr:.0f} V)")
                ch = True
            if st["burned"]:
                new, frac = False, 0.0
            st["frac"] = frac
            if self._set_on(c, new):
                ch = True
        return ch

    def _iterate(self):
        for _ in range(MAX_ITER):
            sol = self._solve()
            self.sol = sol
            if sol["short"]:
                self.fault = "short"
                self._event("err", "KISA DEVRE! Farklı potansiyelli baralar korumasız iletkenle birleşti.")
                return
            if not self._update_logic(sol):
                self.dirty = False
                self.unstable = False
                return
        if not self.unstable:
            self._event("warn", "Kararsız devre (osilasyon): geri besleme kararlı duruma oturmuyor.")
        self.unstable = True

    def _heat(self, dt):
        tripped = False
        for c in self.comps:
            if c.type not in HEAT:
                continue
            st, (hmax, _) = self.st[c.id], HEAT[c.type]
            r = st["i"] / max(c.p["rating"], 1e-6)
            if st["tripped"]:
                st["heat"] = max(0.0, st["heat"] - hmax / 60 * dt)
            elif r > 1.05:
                st["heat"] += (r * r - 1) * dt
                if st["heat"] >= hmax:
                    st["tripped"] = True
                    tripped = True
                    self._event("warn", f"{c.tag or c.type} aşırı yükten açtı ({st['i']:.1f} A)")
            else:
                st["heat"] = max(0.0, st["heat"] - hmax / 60 * dt)
        return tripped

    def step(self, dt=0.0):
        if self.fault:
            return
        self.t += dt
        for c in self.comps:
            if c.type == "JOG":
                st = self.st[c.id]
                if st["nc_wait"] > 0:
                    st["nc_wait"] = max(0.0, st["nc_wait"] - dt)
                    if st["nc_wait"] == 0.0:
                        self.dirty = True
        for c in self.timers:
            st = self.st[c.id]
            mode = c.p["timer_mode"]
            if mode == "TON" and st["on"] and not st["done"]:
                st["elapsed"] += dt
                if st["elapsed"] >= c.p["timer_value"]:
                    st["done"] = True
                    self.dirty = True
            elif mode == "TOF" and not st["on"] and st["done"]:
                st["elapsed"] += dt
                if st["elapsed"] >= c.p["timer_value"]:
                    st["done"] = False
                    self.dirty = True
        for k in range(3):
            if self.dirty:
                self._iterate()
                if self.fault:
                    break
            if not self._heat(dt if k == 0 else 0.0):
                break
            self.dirty = True
        tags = self._tags()
        for c in self.comps:
            self.st[c.id]["closed"] = self._closed(c, tags) if (
                c.type in CONTACTS or c.type in OPERATORS or c.type == "POWER_K") else \
                not (self.st[c.id]["tripped"] or self.st[c.id]["off"])

    # ------------------------------------------------------------------ kullanıcı etkileşimi
    def _group(self, cid):
        c = self.by_id[cid]
        return [o for o in self.comps if o.type in OPERATORS and o.tag == c.tag]

    def operator_press(self, cid, ctrl=False):
        c = self.by_id[cid]
        mode = OPERATORS[c.type][1]
        st = self.st[cid]
        if mode == "momentary":
            if ctrl:
                val, lat = not st["pressed"], not st["pressed"]
            elif st["latched"]:
                val, lat = False, False
            else:
                val, lat = True, False
        else:   # toggle / latch
            val, lat = not st["pressed"], True
        for o in self._group(cid):
            so = self.st[o.id]
            if o.type == "JOG":
                so["nc_wait"] = JOG_RECLOSE if (so["pressed"] and not val) else 0.0
            so["pressed"], so["latched"] = val, lat
        self.dirty = True

    def operator_release(self, cid):
        c = self.by_id[cid]
        if OPERATORS[c.type][1] != "momentary" or self.st[cid]["latched"]:
            return
        for o in self._group(cid):
            so = self.st[o.id]
            if o.type == "JOG" and so["pressed"]:
                so["nc_wait"] = JOG_RECLOSE
            so["pressed"] = False
        self.dirty = True

    def set_pressed(self, tag, pressed, latched=False):
        for o in self.comps:
            if o.type in OPERATORS and o.tag == tag:
                self.st[o.id]["pressed"], self.st[o.id]["latched"] = pressed, latched
        self.dirty = True

    def click_protect(self, cid):
        c, st = self.by_id[cid], self.st[cid]
        hmax = HEAT.get(c.type, (1, 0))[0]
        if c.type in ("FUSE", "FUSE3"):
            if st["tripped"]:
                st["tripped"], st["heat"] = False, 0.0
                self._event("ok", f"{c.tag} sigortası değiştirildi")
        elif c.type in ("MCB", "MCB3"):
            if st["tripped"]:
                st["tripped"], st["heat"] = False, 0.0
            else:
                st["off"] = not st["off"]
        elif c.type == "THERMAL" and st["tripped"]:
            if st["heat"] < hmax * 0.5:
                st["tripped"] = False
                self._event("ok", f"{c.tag} termik rölesi resetlendi")
            else:
                self._event("warn", f"{c.tag} termik rölesi henüz soğumadı")
        self.dirty = True

    def set_fault(self, cid, fault):
        c = self.by_id[cid]
        c.p["fault"] = fault or ""
        if c.type in WIRES:
            self._build_nets()
        self.dirty = True

    # ------------------------------------------------------------------ sorgular
    def _idx_at(self, page, x, y):
        k = (page, x, y)
        if k in self.net_of:
            return self.net_of[k]
        if k in self.interior:
            return self.interior[k]
        for gi, b in enumerate(self.bars):
            if b.page == page and b.hit(x, y):
                return self.bar_net[gi]
        return None

    def net_info(self, page, x, y):
        """(tür, bara no, gerilim, akım var mı). tür: bar | float | short | none"""
        sol = self.sol
        if sol is None:
            return None
        idx = self._idx_at(page, x, y)
        if idx is None:
            return ("none", -1, 0.0, False)
        r = sol["find"](idx)
        if r in sol["short"]:
            return ("short", -1, 0.0, True)
        cur = sol["cur"].get(r, 0.0) > 1e-4
        f = sol["fixed"].get(r)
        if f:
            return ("bar", f[1], abs(f[0]), cur)
        return ("float", -1, abs(sol["volt"](r)), cur)

    def measure(self, page, p1, p2):
        """İki nokta arası gerilim: (volt, 'AC'|'DC')"""
        sol = self.sol
        if sol is None:
            return 0.0, "AC"

        def v(p):
            idx = self._idx_at(page, p[0], p[1])
            return sol["volt"](sol["find"](idx)) if idx is not None else 0j

        kinds = {b.kind for b in self.bars if b.page == page}
        return abs(v(p1) - v(p2)), ("DC" if kinds == {"DC"} else "AC")

    def signals(self):
        out = {}
        for c in self.comps:
            if not c.tag:
                continue
            s = self.st[c.id]
            if c.type in OPERATORS:
                val = s["pressed"]
            elif c.type in ("TIMER", "COUNTER"):
                val = s["done"]
            elif c.type == "THERMAL":
                val = s["tripped"]
            elif c.type in LOADS1 or c.type == "MOTOR3":
                val = s["on"]
            else:
                continue
            out[c.tag] = out.get(c.tag, False) or bool(val)
        return out

    def netlist(self):
        nets = {}
        for c in self.comps:
            if c.type in WIRES or c.type == "NODE":
                continue
            for n, k in c.keys.items():
                nets.setdefault(c.nets[n], []).append(
                    (c.page + 1, c.tag or c.type, SPECS[c.type].tl.get(n, n)))
        for gi, b in enumerate(self.bars):
            nets.setdefault(self.bar_net[gi], []).append((b.page + 1, "BARA", b.name))
        rows = [m for m in nets.values() if len(m) >= 2]
        rows.sort(key=lambda m: (-len(m), m[0]))
        return [(f"N{i + 1:03d}", m) for i, m in enumerate(rows)]

    def validate(self):
        warns, tags = [], {}
        for c in self.comps:
            if c.type in ("COIL", "TIMER", "COUNTER", "THERMAL"):
                tags.setdefault(c.tag, []).append(c)
        for tag, lst in tags.items():
            if len(lst) > 1:
                warns.append(f"'{tag}' etiketi birden fazla bobin/zaman rölesi/sayaçta kullanılıyor.")
        seen = set()
        for c in self.comps:
            if (c.type in CONTACTS or c.type == "POWER_K") and c.tag not in tags and c.tag not in seen:
                seen.add(c.tag)
                warns.append(f"'{c.tag}' kontağına bağlı bobin/zaman rölesi bulunamadı.")
        sol = self._solve(all_closed=True)
        if sol["short"]:
            warns.append("Tüm kontaklar kapalı varsayıldığında kısa devre yolu var (kilitleme/ara kontaklar beklenen "
                         "şekilde çalışmazsa tehlikeli olabilir).")
            return warns
        for c, k, vd, i in sol["branches"]:
            # 3~ motor atlanır: yıldız-üçgen gibi kilitlemeli devrelerde "hepsi kapalı" varsayımı yanıltıcıdır
            if c.type in LOADS1:
                if k == 0 and abs(vd) < 0.5 * c.p["v_rated"]:
                    warns.append(f"{c.tag or c.type}: yeterli gerilim almıyor ({abs(vd):.0f} V / "
                                 f"{c.p['v_rated']:.0f} V) - bağlantıyı veya besleme gerilimini kontrol edin.")
        return warns
