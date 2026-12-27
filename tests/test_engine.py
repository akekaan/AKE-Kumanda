"""Motor ve örnek devre testleri. Çalıştırma:  python -m pytest  veya  python tests/test_engine.py"""
import os
import sys
sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))

from ake_kumanda import examples, project
from ake_kumanda.engine import Simulator, Bar, Comp


def sim_of(proj):
    s = project.make_simulator(proj)
    s.step(0)
    return s


def find(s, typ=None, tag=None):
    return [c for c in s.comps if (typ is None or c.type == typ) and (tag is None or c.tag == tag)]


def one(s, typ, tag):
    r = find(s, typ, tag)
    assert len(r) == 1, (typ, tag, len(r))
    return r[0]


def run(s, seconds, dt=0.1):
    for _ in range(int(round(seconds / dt))):
        s.step(dt)


def press(s, tag, hold=0.3):
    c = [c for c in s.comps if c.tag == tag and c.type in ("BTN_NO", "BTN_NC", "SWITCH", "SWITCH3", "JOG")][0]
    s.operator_press(c.id)
    run(s, hold)
    s.operator_release(c.id)
    run(s, 0.2)


def on(s, typ, tag):
    return s.st[one(s, typ, tag).id]["on"]


def test_start_stop_sealing():
    s = sim_of(examples.ex1())
    assert not on(s, "COIL", "K1") and not on(s, "LAMP", "H1")
    press(s, "S1")
    assert on(s, "COIL", "K1") and on(s, "LAMP", "H1") and on(s, "MOTOR", "M1"), "mühürleme çalışmıyor"
    run(s, 2)
    assert on(s, "COIL", "K1")
    press(s, "S0")
    assert not on(s, "COIL", "K1") and not on(s, "MOTOR", "M1")
    assert s.fault is None


def test_seal_contact_fault_stuck_open():
    s = sim_of(examples.ex1())
    seal = [c for c in find(s, "NO_CONTACT", "K1") if c.y == 200][0]
    s.set_fault(seal.id, "stuck_open")
    press(s, "S1")
    assert not on(s, "COIL", "K1"), "mühür kontağı arızalıyken bobin bırakmalı"


def test_on_delay_timer():
    s = sim_of(examples.ex2())
    assert not on(s, "LAMP", "H1") and not on(s, "LAMP", "H2")
    press(s, "Q1")
    run(s, 0.2)
    assert on(s, "LAMP", "H2") and not on(s, "LAMP", "H1")
    run(s, 3.0)
    assert on(s, "LAMP", "H1") and not on(s, "LAMP", "H2")
    press(s, "Q1")
    assert not on(s, "LAMP", "H1")


def test_forward_reverse_interlock():
    s = sim_of(examples.ex3())
    press(s, "S1")
    assert on(s, "COIL", "K1") and not on(s, "COIL", "K2")
    press(s, "S2")
    assert on(s, "COIL", "K1") and not on(s, "COIL", "K2"), "kilitleme çalışmıyor"
    press(s, "S0")
    press(s, "S2")
    assert on(s, "COIL", "K2") and not on(s, "COIL", "K1")


def test_dol_three_phase():
    s = sim_of(examples.ex4())
    m = one(s, "MOTOR3", "M1")
    assert not s.st[m.id]["on"]
    press(s, "S1")
    assert on(s, "COIL", "K1")
    assert on(s, "MOTOR3", "M1")
    assert s.st[m.id]["frac"] > 0.97, s.st[m.id]["frac"]     # üçgen: 398 V / 400 V
    assert s.fault is None
    press(s, "S0")
    assert not on(s, "MOTOR3", "M1")


def test_overload_trips_thermal():
    s = sim_of(examples.ex4())
    press(s, "S1")
    m = one(s, "MOTOR3", "M1")
    s.set_fault(m.id, "overload")
    run(s, 80)
    assert s.st[one(s, "THERMAL", "F1").id]["tripped"], "termik röle açmadı"
    assert not on(s, "COIL", "K1") and not on(s, "MOTOR3", "M1")


def test_star_delta_sequence():
    s = sim_of(examples.ex5())
    m = one(s, "MOTOR3", "M1")
    press(s, "S1")
    assert on(s, "COIL", "K1") and on(s, "COIL", "K3") and not on(s, "COIL", "K2")
    assert 0.55 < s.st[m.id]["frac"] < 0.6, s.st[m.id]["frac"]    # yıldız: 230 V / 400 V
    run(s, 3)
    assert on(s, "COIL", "K3") and not on(s, "COIL", "K2")
    run(s, 2.5)
    assert on(s, "COIL", "K2") and not on(s, "COIL", "K3"), "üçgene geçmedi"
    assert s.st[m.id]["frac"] > 0.97, s.st[m.id]["frac"]
    assert s.fault is None
    run(s, 5)
    assert on(s, "COIL", "K2") and on(s, "COIL", "K1")
    press(s, "S0")
    assert not on(s, "COIL", "K1") and not on(s, "COIL", "K2")


def _mini(comps_fn, bars=None):
    bars = bars or [Bar(0, "L", "V", 0, 0, 400, 230, "AC"), Bar(0, "N", "V", 400, 0, 400, 0, "AC")]
    return Simulator([{"bars": bars, "comps": comps_fn()}])


def test_series_lamps_share_voltage():
    def mk():
        return [Comp(0, "WIRE_H", "", 0, 0, 100, length=60), Comp(1, "LAMP", "H1", 0, 60, 100),
                Comp(2, "LAMP", "H2", 0, 120, 100), Comp(3, "WIRE_H", "", 0, 180, 100, length=220)]
    s = _mini(mk)
    s.step(0)
    assert abs(s.st[1]["v"] - 115) < 1 and abs(s.st[2]["v"] - 115) < 1
    assert 0.2 < s.st[1]["frac"] < 0.3


def test_overvoltage_burns_coil():
    def mk():
        return [Comp(0, "WIRE_H", "", 0, 0, 100, length=60), Comp(1, "COIL", "K1", 0, 60, 100, v_rated=24.0),
                Comp(2, "WIRE_H", "", 0, 120, 100, length=280)]
    s = _mini(mk)
    s.step(0)
    assert s.st[1]["burned"] and not s.st[1]["on"]
    assert any("yandı" in m for _, m in s.drain_events())


def test_dc_supply_and_coil_rating():
    bars = [Bar(0, "+24V", "V", 0, 0, 400, 24, "DC"), Bar(0, "0V", "V", 400, 0, 400, 0, "DC")]

    def mk():
        return [Comp(0, "WIRE_H", "", 0, 0, 100, length=60), Comp(1, "COIL", "K1", 0, 60, 100, v_rated=24.0),
                Comp(2, "WIRE_H", "", 0, 120, 100, length=280)]
    s = _mini(mk, bars)
    s.step(0)
    assert s.st[1]["on"] and not s.st[1]["burned"]
    assert s.measure(0, (0, 100), (400, 100))[1] == "DC"


def test_hard_short_circuit_detected():
    s = _mini(lambda: [Comp(0, "WIRE_H", "", 0, 0, 100, length=400)])
    s.step(0)
    assert s.fault == "short"
    assert s.net_info(0, 200, 120)[0] == "short"


def test_mcb_trips_on_short_and_resets():
    def mk():
        return [Comp(0, "WIRE_H", "", 0, 0, 100, length=40), Comp(1, "MCB", "Q1", 0, 40, 100, rating=10.0),
                Comp(2, "WIRE_H", "", 0, 100, 100, length=300)]
    s = _mini(mk)
    s.step(0.1)
    assert s.fault is None and s.st[1]["tripped"], "MCB kısa devrede açmalı"
    s.step(0.1)
    assert s.fault is None
    s.click_protect(1)       # reset
    s.step(0.1)
    assert s.st[1]["tripped"], "kısa devre sürdüğü için tekrar açmalı"


def test_counter():
    def mk():
        return [Comp(0, "WIRE_H", "", 0, 0, 100, length=60),
                Comp(1, "BTN_NO", "S1", 0, 60, 100),
                Comp(2, "WIRE_H", "", 0, 120, 100, length=40),
                Comp(3, "COUNTER", "C1", 0, 160, 100, preset=2),
                Comp(4, "WIRE_H", "", 0, 220, 100, length=180)]
    s = _mini(mk)
    s.step(0)
    for _ in range(2):
        s.operator_press(1); s.step(0.1); s.operator_release(1); s.step(0.1)
    assert s.st[3]["count"] == 2 and s.st[3]["done"]


def test_project_roundtrip_and_migration():
    legacy = [{"type": "COIL", "name": "x", "tag": "K1", "x": 640, "y": 100, "timer_value": 5, "length": 60}]
    p = project.migrate(legacy)
    project.check_project(p)
    assert p["version"] == project.VERSION and p["pages"][0]["bars"][0]["pos"] == 100
    v2 = project.migrate({"version": 2, "items": legacy})
    assert len(v2["pages"][0]["items"]) == 1


def test_bom_and_netlist():
    p = examples.ex5()
    rows = project.bom_rows(p)
    assert any("Motor (3~)" in r[0] for r in rows)
    nets = project.netlist_rows(p)
    assert nets and all(len(r) == 4 for r in nets)


def test_validation_flags_problems():
    p = examples.ex1()
    p["pages"][0]["items"].append(dict(type="NO_CONTACT", tag="K9", x=300, y=600, rot=0, length=60))
    s = project.make_simulator(p)
    assert any("K9" in w for w in s.validate())
    assert not any("K1" in w and "birden" in w for w in s.validate())


def test_rotation_terminals():
    from ake_kumanda.catalog import terminals
    t = terminals("COIL", 100, 100, 1)
    assert set(t["1"] for _ in [0]) and t["1"] == (140, 100) and t["2"] == (140, 160)


def test_save_atomic_roundtrip_and_failure_keeps_old_file():
    import json, tempfile
    with tempfile.TemporaryDirectory() as d:
        path = os.path.join(d, "devre.ake")
        data = examples.ex5()
        project.save_json_atomic(path, data)
        back = project.migrate(json.load(open(path, encoding="utf-8")))
        project.check_project(back)
        assert len(back["pages"][0]["items"]) == len(data["pages"][0]["items"])
        assert oct(os.stat(path).st_mode & 0o777) in ("0o644", "0o664", "0o666", "0o600", "0o640"), "izin"
        old = open(path, "rb").read()
        bad = {"pages": []}
        bad["self"] = bad                                  # döngüsel yapı: JSON üretilemez
        try:
            project.save_json_atomic(path, bad)
            raise AssertionError("hata beklenirdi")
        except ValueError:
            pass
        assert open(path, "rb").read() == old, "başarısız kayıt eski dosyayı bozmamalı"
        assert [f for f in os.listdir(d) if f.endswith(".tmp")] == [], "geçici dosya kalmamalı"
        # JSON'a çevrilemeyen değerler çökmesin
        project.save_json_atomic(path, {"a": {1, 2}, "b": 3 + 4j, "c": object.__new__(type("X", (), {}))})


def test_recent_list_handles_qsettings_str():
    assert project.recent_list(None) == [] and project.recent_list("/a.ake") == ["/a.ake"]
    r = project.push_recent("/a.ake", "/b.ake")           # QSettings tek elemanı str döndürür
    assert r == ["/b.ake", "/a.ake"], r
    r = project.push_recent(r, "/a.ake")
    assert r == ["/a.ake", "/b.ake"]
    many = [f"/{i}.ake" for i in range(20)]
    assert len(project.push_recent(many, "/new.ake")) == 8


def test_timer_value_six_seconds():
    s = sim_of(examples.ex2())
    tm = one(s, "TIMER", "T1")
    tm.p["timer_value"] = 6.0
    press(s, "Q1")
    run(s, 5.5)
    assert not on(s, "LAMP", "H1")
    run(s, 1.0)
    assert on(s, "LAMP", "H1")


def test_jog_button_runs_only_while_pressed():
    s = sim_of(examples.ex7())
    jog = one(s, "JOG", "S2")
    s.operator_press(jog.id); run(s, 0.3)
    assert on(s, "COIL", "K1") and on(s, "MOTOR", "M1"), "jog basılıyken çalışmalı"
    s.operator_release(jog.id); s.step(0); run(s, 0.3)
    assert not on(s, "COIL", "K1") and not on(s, "MOTOR", "M1"), "jog bırakılınca durmalı (mühür tutmamalı)"
    assert s.fault is None


def test_jog_also_breaks_seal_and_start_still_latches():
    s = sim_of(examples.ex7())
    press(s, "S1")
    assert on(s, "COIL", "K1"), "start mühürlemeli"
    run(s, 1)
    assert on(s, "COIL", "K1")
    jog = one(s, "JOG", "S2")
    s.operator_press(jog.id); run(s, 0.3)
    assert on(s, "COIL", "K1")                       # NO kolu enerjili tutar
    s.operator_release(jog.id); s.step(0); run(s, 0.3)
    assert not on(s, "COIL", "K1"), "jog mührü keser, bırakınca durur"


def _limit_circuit(kind):
    from ake_kumanda.engine import Bar, Comp, Simulator
    comps = [Comp(0, "WIRE_H", "", 0, 0, 100, length=60), Comp(1, kind, "B1", 0, 60, 100),
             Comp(2, "WIRE_H", "", 0, 120, 100, length=40), Comp(3, "COIL", "K1", 0, 160, 100),
             Comp(4, "WIRE_H", "", 0, 220, 100, length=180)]
    bars = [Bar(0, "L", "V", 0, 0, 400, 230, "AC"), Bar(0, "N", "V", 400, 0, 400, 0, "AC")]
    s = Simulator([{"bars": bars, "comps": comps}])
    s.step(0)
    return s


def test_limit_switch_no_and_nc():
    s = _limit_circuit("LIMIT")                       # NO: normalde açık
    assert not s.st[3]["on"]
    s.operator_press(1); s.step(0)
    assert s.st[3]["on"], "NO limit basılınca iletmeli (ve basılı kalmalı)"
    s.operator_release(1); s.step(0)
    assert s.st[3]["on"], "limit anahtarı toggle: tekrar tıklanana kadar basılı kalır"
    s.operator_press(1); s.step(0)
    assert not s.st[3]["on"]
    s = _limit_circuit("LIMIT_NC")                    # NC: normalde kapalı
    assert s.st[3]["on"]
    s.operator_press(1); s.step(0)
    assert not s.st[3]["on"], "NC limit basılınca kesmeli"
    s.operator_press(1); s.step(0)
    assert s.st[3]["on"]


def test_three_pole_main_switch_gates_motor():
    p = examples.ex4()
    for d in p["pages"][0]["items"]:
        if d["type"] == "MCB3":
            d["type"] = "SWITCH3"
    s = sim_of(p)
    press(s, "S1")
    assert on(s, "COIL", "K1") and not on(s, "MOTOR3", "M1"), "ana şalter açıkken motor çalışmamalı"
    press(s, "Q1")                                    # şalteri kapat
    assert on(s, "MOTOR3", "M1")
    press(s, "Q1")
    assert not on(s, "MOTOR3", "M1")


def test_three_pole_fuse_blows_on_overload():
    p = examples.ex4()
    for d in p["pages"][0]["items"]:
        if d["type"] == "MCB3":
            d["type"] = "FUSE3"; d["rating"] = 1.5
    s = sim_of(p)
    press(s, "S1")
    assert on(s, "MOTOR3", "M1")
    run(s, 80, 0.5)
    assert s.st[one(s, "FUSE3", "Q1").id]["tripped"], "3P sigorta atmalı"
    assert not on(s, "MOTOR3", "M1")


def test_two_page_example_shares_tags():
    s = sim_of(examples.ex6())
    assert len(s.pages) == 2
    press(s, "S1")
    assert on(s, "COIL", "K1") and on(s, "MOTOR3", "M1"), "kumanda sayfası güç sayfasındaki kontaktörü çekmeli"
    s.set_fault(one(s, "MOTOR3", "M1").id, "overload")
    run(s, 80, 0.5)
    assert s.st[one(s, "THERMAL", "F1").id]["tripped"]
    assert not on(s, "COIL", "K1"), "termik (güç sayfası) kumanda sayfasındaki F1 NC'yi açmalı"


def test_new_catalog_items_roundtrip_and_bom():
    from ake_kumanda.catalog import SPECS, terminals
    for t in ("JOG", "LIMIT", "LIMIT_NC", "SWITCH3", "FUSE3"):
        assert t in SPECS
    assert len(terminals("JOG", 100, 100)) == 4 and len(terminals("SWITCH3", 100, 100)) == 6
    rows = project.bom_rows(examples.ex7())
    assert any("Jog" in r[0] for r in rows)
    p = project.new_project("AC3")
    assert p["pages"][0]["supply"] == "AC3" and len(p["pages"][0]["bars"]) == 5


if __name__ == "__main__":
    fails = 0
    for name, fn in sorted(globals().items()):
        if name.startswith("test_") and callable(fn):
            try:
                fn()
                print("OK   ", name)
            except Exception as e:                       # noqa
                fails += 1
                import traceback; traceback.print_exc()
                print("HATA ", name, repr(e))
    sys.exit(1 if fails else 0)
