import unittest
from ake_kumanda import kablo


def proje():
    def item(t, tag, x, y, **k):
        return {"type": t, "tag": tag, "x": x, "y": y, "rot": 0, "length": 60, **k}
    from ake_kumanda.catalog import terminals
    bx, by = terminals("BTN_NO", 0, 0)["2"]
    cx, cy = terminals("COIL", 0, 0)["1"]
    items = [item("BTN_NO", "S1", 0, 0), item("COIL", "K1", bx - cx, by - cy),
             item("NO_CONTACT", "K1", 600, 0), item("NO_CONTACT", "K1", 900, 0)]
    return {"version": 1, "meta": {}, "pages": [{"bars": [], "items": items}]}


class Kablo(unittest.TestCase):
    def test_numara_ve_klemens(self):
        rows, labels, pins, _ = kablo.wiring(proje())
        self.assertEqual(sorted(p["1"] for p in pins.values() if p["1"] in ("13", "23")), ["13", "23"])
        self.assertEqual(rows, [["1", 1, "K1:A1", "S1:4"]])
        self.assertEqual(labels[0][0][2], "1")
