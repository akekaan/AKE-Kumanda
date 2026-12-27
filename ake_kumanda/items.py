"""AKE Kumanda - sahne elemanları (QGraphicsItem), çizimler ve geri al komutları."""
import math
from PyQt6.QtWidgets import QGraphicsItem, QMenu
from PyQt6.QtGui import QColor, QPen, QBrush, QPainter, QPainterPath, QFont, QUndoCommand
from PyQt6.QtCore import Qt, QRectF, QPointF

from .catalog import (GRID, WIRES, CONTACTS, OPERATORS, PROTECT1, PROTECT3, LOADS1, POLES, SPECS,
                      PROP_DEFAULTS, PROP_KEYS, terminals, interior_points, rot_pt, fault_options,
                      FAULT_LABELS)
from .theme import T
from . import i18n


def snap(v):
    return int(round(v / GRID)) * GRID


def font(px, bold=False):
    f = QFont("Arial")
    f.setPixelSize(px)          # piksel boyutu: PDF/SVG çıktısında ölçekle uyumlu kalır
    f.setBold(bold)
    return f


def info_color(info):
    """Motorun net_info sonucunu renge çevirir (None: bilgi yok)."""
    if not info:
        return None
    kind, gi, _, _ = info
    if kind == "bar":
        return QColor(SymbolItem.bar_colors[gi]) if gi < len(SymbolItem.bar_colors) else QColor("#e74c3c")
    if kind == "short":
        return QColor("#e67e22")
    return QColor(T["gray"])


# ---------------------------------------------------------------------------- komutlar
class ItemsCommand(QUndoCommand):
    def __init__(self, scene, items, add, text):
        super().__init__(text)
        self.scene, self.items, self.add = scene, list(items), add

    def _add(self):
        for i in self.items:
            if i.scene() is None:
                self.scene.addItem(i)

    def _remove(self):
        for i in self.items:
            if i.scene() is self.scene:
                self.scene.removeItem(i)

    def redo(self):
        self._add() if self.add else self._remove()

    def undo(self):
        self._remove() if self.add else self._add()


class MoveCommand(QUndoCommand):
    def __init__(self, moves, text="Bileşen taşı"):
        super().__init__(text)
        self.moves = moves      # [(item, eski, yeni)]

    def redo(self):
        for it, _, new in self.moves:
            it.setPos(new)

    def undo(self):
        for it, old, _ in self.moves:
            it.setPos(old)


class PropCommand(QUndoCommand):
    def __init__(self, item, old, new, text):
        super().__init__(text)
        self.item, self.old, self.new = item, old, new

    def redo(self):
        self.item.set_props(self.new)

    def undo(self):
        self.item.set_props(self.old)


class BarsCommand(QUndoCommand):
    def __init__(self, main, scene, old, new, text):
        super().__init__(text)
        self.main, self.scene, self.old, self.new = main, scene, old, new

    def redo(self):
        self.scene.configure(self.new)
        self.main.after_edit()

    def undo(self):
        self.scene.configure(self.old)
        self.main.after_edit()


# ---------------------------------------------------------------------------- eleman
class SymbolItem(QGraphicsItem):
    bar_colors = []          # simülasyon başlarken ana pencere doldurur
    show_terms = False

    def __init__(self, type, tag=None, **props):
        super().__init__()
        sp = SPECS[type]
        self.spec, self.type = sp, type
        self.tag = tag if tag is not None else (sp.prefix + "1" if sp.prefix else "")
        base = dict(PROP_DEFAULTS)
        base.update(sp.defaults)
        base.update({"rot": 0, "length": 60})
        base.update({k: v for k, v in props.items() if k in PROP_KEYS and k != "tag"})
        self.timer_value = float(base["timer_value"])
        self.timer_mode = base["timer_mode"]
        self.v_rated, self.power = float(base["v_rated"]), float(base["power"])
        self.rating, self.preset = float(base["rating"]), int(base["preset"])
        self.conn, self.fault = base["conn"], base["fault"]
        self.rot = int(base["rot"]) % 4 if sp.rot else 0
        self.length = max(GRID, snap(base["length"]))
        # simülasyon görünümü
        self.cid, self.page_idx = -1, 0
        self.sim_on, self.st, self.tinfo = False, None, {}
        self.xref, self.hide_fault, self.angle, self._key = "", False, 0, None
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsMovable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemIsSelectable, True)
        self.setFlag(QGraphicsItem.GraphicsItemFlag.ItemSendsGeometryChanges, True)
        self.setZValue(0 if type in WIRES else (2 if type == "NODE" else 1))

    # ---- veri
    def get_props(self):
        return {k: getattr(self, k) for k in PROP_KEYS}

    def set_props(self, d):
        self.prepareGeometryChange()
        for k, v in d.items():
            if k not in PROP_KEYS:
                continue
            # Arayüz bileşenleri (QDoubleSpinBox vb.) float döndürür; doğru türe çevir
            if k == "length":
                v = max(GRID, snap(float(v)))
            elif k in ("rot", "preset"):
                v = int(round(float(v)))
            elif k in ("timer_value", "v_rated", "power", "rating"):
                v = float(v)
            elif k == "tag":
                v = str(v)
            setattr(self, k, v)
        self.rot = int(self.rot) % 4 if self.spec.rot else 0
        self.update()

    def to_dict(self):
        d = {"type": self.type, "x": self.pos().x(), "y": self.pos().y()}
        d.update(self.get_props())
        return d

    @staticmethod
    def from_dict(d, dx=0, dy=0):
        if d["type"] not in SPECS:
            raise ValueError(f"Bilinmeyen bileşen türü: {d['type']}")
        props = {k: d[k] for k in PROP_KEYS if k in d and k != "tag"}
        it = SymbolItem(d["type"], d.get("tag", ""), **props)
        it.setPos(QPointF(snap(d["x"] + dx), snap(d["y"] + dy)))
        return it

    def term_points(self):
        return terminals(self.type, int(round(self.pos().x())), int(round(self.pos().y())), self.rot, self.length)

    def interior(self):
        return interior_points(self.type, int(round(self.pos().x())), int(round(self.pos().y())), self.length)

    def main_window(self):
        sc = self.scene()
        return getattr(getattr(sc, "canvas", None), "main", None) if sc is not None else None

    # ---- simülasyon durumu
    def closed_view(self):
        if self.st is not None:
            return self.st["closed"]
        t = self.type
        if t == "NC_CONTACT":
            return True
        if t in OPERATORS:
            return OPERATORS[t][0] == "NC"
        return t in PROTECT1 or t in PROTECT3

    def apply_sim(self, st, tinfo, flow_on):
        s = st
        key = (s["on"], s["done"], s["closed"], s["tripped"], s["off"], s["burned"], s["pressed"], s["latched"],
               round(s["frac"], 2), s["count"], round(s["elapsed"], 1), tuple(sorted(tinfo.items())))
        anim = (self.type in ("MOTOR", "MOTOR3") and s["on"]) or \
               (self.type in WIRES and flow_on and any(v and v[3] for v in tinfo.values()))
        self.st, self.tinfo = st, tinfo
        if key != self._key or anim:
            self._key = key
            self.update()

    # ---- geometri
    def boundingRect(self):
        t, sp = self.type, self.spec
        if t == "WIRE_H":
            return QRectF(-4, 0, self.length + 8, 40)
        if t == "WIRE_V":
            return QRectF(0, -4, 40, self.length + 8)
        if t == "NODE":
            return QRectF(0, 0, 40, 40)
        return QRectF(-4, -8, sp.w + 96, sp.h + 18)

    def shape(self):
        p = QPainterPath()
        t, sp = self.type, self.spec
        if t == "WIRE_H":
            p.addRect(QRectF(-4, 10, self.length + 8, 20))
        elif t == "WIRE_V":
            p.addRect(QRectF(10, -4, 20, self.length + 8))
        elif t == "NODE":
            p.addRect(QRectF(10, 10, 20, 20))
        else:
            p.addRect(QRectF(0, 0, sp.w, sp.h))
        return p

    def itemChange(self, change, value):
        if change == QGraphicsItem.GraphicsItemChange.ItemPositionChange and self.scene():
            return QPointF(snap(value.x()), snap(value.y()))
        return super().itemChange(change, value)

    # ---- fare
    def mousePressEvent(self, event):
        m = self.main_window()
        if m and m.simulation_running:
            event.accept()
            if event.button() == Qt.MouseButton.LeftButton:
                m.sim_press(self, bool(event.modifiers() & Qt.KeyboardModifier.ControlModifier))
            return
        super().mousePressEvent(event)

    def mouseReleaseEvent(self, event):
        m = self.main_window()
        if m and m.simulation_running:
            event.accept()
            m.sim_release(self)
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event):
        m = self.main_window()
        if m is None:
            return
        if m.simulation_running:
            self.mousePressEvent(event)
            return
        event.accept()
        try:
            if self.type in WIRES:
                m.auto_connect_wire(self)
            elif self.type == "TIMER":
                m.edit_timer(self)
            elif self.type != "NODE":
                m.edit_tag(self)
        except Exception as e:           # hata olsa bile uygulama kapanmasın
            m.log(f"İşlem hatası: {e}", "err")

    def contextMenuEvent(self, event):
        m = self.main_window()
        if m is None:
            return
        menu, acts = QMenu(), {}

        def add(text, key, parent=menu):
            acts[parent.addAction(text)] = key

        run = m.simulation_running
        if not run:
            if self.type in WIRES:
                add("Kabloyu Uzat (+20px)", "ext")
                add("Kabloyu Kısalt (-20px)", "short")
                add(i18n.tr("Seçili Kabloyu Otomatik Bağla"), "auto")
            elif self.type != "NODE":
                add("Etiketi Değiştir", "tag")
                if self.type == "TIMER":
                    add("Zaman Ayarları...", "timer")
                if self.spec.rot:
                    add(i18n.tr("Döndür") + "  (R)", "rotate")
                add(i18n.tr("Çoğalt"), "dup")
            menu.addSeparator()
        else:
            if self.type in PROTECT1 or self.type in PROTECT3:
                add("Reset / Aç-Kapa", "reset")
        opts = fault_options(self.type)
        if opts:
            sub = menu.addMenu("Arıza ekle")
            for code in opts:
                add(FAULT_LABELS[code][0 if i18n.LANG == "tr" else 1], "fault:" + code, sub)
            if self.fault:
                add("Arızayı kaldır", "fault:", sub)
        if not run:
            menu.addSeparator()
            add(i18n.tr("Sil"), "del")
        if acts:
            key = acts.get(menu.exec(event.screenPos()))
            if key:
                m.item_menu_action(self, key)

    # ---- çizim
    def tc(self, name):
        if self.sim_on:
            return info_color(self.tinfo.get(name)) or QColor(T["gray"])
        return QColor(T["fg"])

    def _leads(self, p, a_end, b_start, w=3):
        p.setPen(QPen(self.tc("1"), w))
        p.drawLine(0, 20, a_end, 20)
        p.setPen(QPen(self.tc("2"), w))
        p.drawLine(b_start, 20, 60, 20)

    def _text(self, p, txt, px=8, color=None):
        p.save()
        p.translate(30, 20)
        p.rotate(-90 * self.rot)
        p.setFont(font(px, True))
        p.setPen(QColor(color or T["fg"]))
        p.drawText(QRectF(-18, -14, 36, 28), Qt.AlignmentFlag.AlignCenter, txt)
        p.restore()

    def paint(self, p, option, widget=None):
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        t, sp = self.type, self.spec
        if self.isSelected():
            p.setPen(QPen(QColor(T["sel"]), 1, Qt.PenStyle.DashLine))
            p.setBrush(Qt.BrushStyle.NoBrush)
            p.drawRect(self.shape().boundingRect())
        if t in WIRES or t == "NODE":
            self._paint_wire(p)
            return
        fg = QColor(T["fg"])
        p.setBrush(Qt.BrushStyle.NoBrush)
        if sp.w == 60 and sp.h == 60:
            p.save()
            if self.rot:
                p.translate(30, 30)
                p.rotate(90 * self.rot)
                p.translate(-30, -30)
            self._body2(p, fg)
            p.restore()
        else:
            self._body_multi(p, fg)
        self._labels(p)
        if self.fault and not self.hide_fault:
            p.setPen(QPen(QColor("#c0392b"), 1))
            p.setBrush(QBrush(QColor("#e74c3c")))
            cx = 54 if sp.w == 60 else sp.w - 4
            p.drawEllipse(QPointF(cx, 6), 6, 6)
            p.setPen(QColor("white"))
            p.setFont(font(9, True))
            p.drawText(QRectF(cx - 6, 0, 12, 12), Qt.AlignmentFlag.AlignCenter, "!")

    def _paint_wire(self, p):
        info = self.tinfo.get("1") if self.sim_on else None
        col = info_color(info) if info else QColor(T["wire"])
        if self.type == "NODE":
            p.setBrush(QBrush(col))
            p.setPen(Qt.PenStyle.NoPen)
            p.drawEllipse(QPointF(20, 20), 5, 5)
            return
        pen = QPen(col, 4 if info and info[0] == "short" else 3)
        pen.setCapStyle(Qt.PenCapStyle.RoundCap)
        horiz = self.type == "WIRE_H"
        a, b = (QPointF(0, 20), QPointF(self.length, 20)) if horiz else (QPointF(20, 0), QPointF(20, self.length))
        if self.fault == "broken" and not self.hide_fault:
            pen.setStyle(Qt.PenStyle.DotLine)
            pen.setColor(QColor("#e74c3c"))
        p.setPen(pen)
        p.drawLine(a, b)
        sc = self.scene()
        if self.sim_on and info and info[3] and getattr(sc, "flow_on", False) and self.fault != "broken":
            ph = getattr(sc, "flow_phase", 0.0) * 24
            p.setPen(Qt.PenStyle.NoPen)
            p.setBrush(QBrush(QColor("#f9e79f")))
            s = ph
            while s < self.length:
                p.drawEllipse(QPointF(s, 20) if horiz else QPointF(20, s), 2.6, 2.6)
                s += 24

    def _blade(self, p, closed, color):
        p.setPen(QPen(color, 2))
        p.drawLine(15, 20, 45, 20) if closed else p.drawLine(15, 20, 45, 10)

    def _body2(self, p, fg):
        t, st = self.type, self.st
        on = bool(st and st["on"])
        burned = bool(st and st["burned"])
        closed = self.closed_view()
        if t in CONTACTS or t in OPERATORS:
            self._leads(p, 15, 45)
            self._blade(p, closed, self.tc("1") if (closed and self.sim_on) else fg)
            nc = t == "NC_CONTACT" or (t in OPERATORS and OPERATORS[t][0] == "NC")
            if nc:
                p.setPen(QPen(QColor("#e74c3c"), 2))
                p.drawLine(20, 28, 40, 12)
            pressed = bool(st and st["pressed"])
            p.setPen(QPen(fg, 2))
            if t in ("BTN_NO", "BTN_NC", "LIMIT", "LIMIT_NC"):
                hy = 6 if pressed else 0
                p.drawLine(30, 14, 30, hy + 2)
                p.drawLine(22, hy + 2, 38, hy + 2) if t not in ("LIMIT", "LIMIT_NC") else p.drawEllipse(QPointF(30, hy), 4, 4)
            elif t == "SWITCH":
                p.drawLine(30, 14, 30, 4)
                p.setBrush(QBrush(QColor("#f39c12") if pressed else QColor(T["box"])))
                p.drawEllipse(QPointF(30, 2), 4, 4)
            elif t == "ESTOP":
                p.drawLine(30, 14, 30, 6)
                p.setBrush(QBrush(QColor("#c0392b")))
                p.drawEllipse(QPointF(30, 0 if not pressed else 4), 8, 6)
            elif t == "SENSOR":
                p.setBrush(QBrush(QColor("#f1c40f") if pressed else QColor(T["box"])))
                d = QPainterPath()
                d.moveTo(30, 0); d.lineTo(40, 6); d.lineTo(30, 12); d.lineTo(20, 6); d.closeSubpath()
                p.drawPath(d)
        elif t in PROTECT1:
            self._leads(p, 15, 45)
            p.setPen(QPen(fg, 2))
            if t == "FUSE":
                p.setBrush(QBrush(QColor("#e74c3c") if (st and st["tripped"]) else QColor(T["box"])))
                p.drawRect(15, 14, 30, 12)
                p.drawLine(15, 20, 45, 20)
            else:
                self._blade(p, closed, fg)
                p.setFont(font(8, True))
                p.drawText(QRectF(18, -2, 30, 12), Qt.AlignmentFlag.AlignCenter, "I>")
        else:   # yükler
            if t == "MOTOR":
                self._leads(p, 14, 46)
                p.setPen(QPen(fg, 2))
                p.setBrush(QBrush(QColor("#58d68d")) if on else Qt.BrushStyle.NoBrush)
                p.drawEllipse(14, 4, 32, 32)
                if on:
                    p.setPen(QPen(QColor("#1e8449"), 2))
                    for k in range(3):
                        a = math.radians(self.angle + k * 120)
                        p.drawLine(QPointF(30, 20), QPointF(30 + 12 * math.cos(a), 20 + 12 * math.sin(a)))
                self._text(p, "M", 12)
            elif t == "LAMP":
                self._leads(p, 15, 39)
                f = st["frac"] if st else 0
                if on:
                    p.setPen(Qt.PenStyle.NoPen)
                    p.setBrush(QBrush(QColor(241, 196, 15, int(30 + 90 * f))))
                    p.drawEllipse(QPointF(27, 20), 21, 21)
                p.setPen(QPen(fg, 2))
                p.setBrush(QBrush(QColor(241, 196, int(15 + 140 * (1 - f)))) if on else Qt.BrushStyle.NoBrush)
                p.drawEllipse(15, 8, 24, 24)
                p.drawLine(20, 14, 34, 26); p.drawLine(34, 14, 20, 26)
            else:
                self._leads(p, 14, 46)
                p.setPen(QPen(fg, 2))
                fill = {"COIL": "#2ecc71", "SOLENOID": "#5dade2", "COUNTER": "#af7ac5",
                        "COUNTER_RST": "#af7ac5", "BUZZER": "#f5b041"}.get(t)
                if t == "TIMER":
                    fill = "#e67e22" if (st and st["done"]) else "#f8c471"
                active = on or (t == "TIMER" and st and st["done"])
                p.setBrush(QBrush(QColor(fill)) if active and fill else Qt.BrushStyle.NoBrush)
                p.drawRect(14, 6, 32, 28)
                label = {"TIMER": self.timer_mode, "COUNTER": "CTR", "COUNTER_RST": "RST",
                         "BUZZER": "BZ", "SOLENOID": "Y", "COIL": ""}[t]
                if label:
                    self._text(p, label, 8)
        if burned:
            p.setPen(QPen(QColor("#c0392b"), 3))
            p.drawLine(12, 4, 48, 36); p.drawLine(48, 4, 12, 36)

    def _body_multi(self, p, fg):
        t, st = self.type, self.st
        closed = self.closed_view()
        if t == "JOG":
            self._body_jog(p, fg)
            return
        if t == "MOTOR3":
            for name, (x, y) in self.spec.terms.items():
                p.setPen(QPen(self.tc(name), 3))
                p.drawLine(x, y, x, 20 if y == 0 else 60)
            on = bool(st and st["on"])
            p.setPen(QPen(fg, 2))
            p.setBrush(QBrush(QColor("#58d68d")) if on else Qt.BrushStyle.NoBrush)
            p.drawRoundedRect(QRectF(8, 20, 104, 40), 8, 8)
            if on:
                p.setPen(QPen(QColor("#1e8449"), 2))
                for k in range(3):
                    a = math.radians(self.angle + k * 120)
                    p.drawLine(QPointF(30, 40), QPointF(30 + 12 * math.cos(a), 40 + 12 * math.sin(a)))
            p.setPen(QColor(fg))
            p.setFont(font(12, True))
            p.drawText(QRectF(50, 20, 62, 40), Qt.AlignmentFlag.AlignCenter, "M 3~")
            if st and st["burned"]:
                p.setPen(QPen(QColor("#c0392b"), 3))
                p.drawLine(8, 20, 112, 60); p.drawLine(112, 20, 8, 60)
            return
        for i, x in enumerate((20, 60, 100)):
            ta, tb = POLES[i]
            p.setPen(QPen(self.tc(ta), 3)); p.drawLine(x, 0, x, 20)
            p.setPen(QPen(self.tc(tb), 3)); p.drawLine(x, 60, x, 80)
            p.setPen(QPen(fg, 2))
            if t == "THERMAL":
                p.setBrush(QBrush(QColor("#e74c3c")) if (st and st["tripped"]) else Qt.BrushStyle.NoBrush)
                p.drawRect(x - 8, 24, 16, 32)
                p.drawLine(x - 8, 40, x - 3, 30); p.drawLine(x - 3, 30, x + 3, 50); p.drawLine(x + 3, 50, x + 8, 40)
                p.drawLine(x, 20, x, 24); p.drawLine(x, 56, x, 60)
            elif t == "FUSE3":
                p.setBrush(QBrush(QColor("#e74c3c")) if (st and st["tripped"]) else QBrush(QColor(T["box"])))
                p.drawRect(x - 6, 24, 12, 32)
                p.drawLine(x, 20, x, 60)
            else:
                p.drawLine(x, 20, x, 60) if closed else p.drawLine(x, 20, x - 14, 56)
        p.setPen(QPen(fg, 1, Qt.PenStyle.DashLine))
        p.drawLine(20, 40, 100, 40)
        if t == "SWITCH3":                           # kol
            p.setPen(QPen(fg, 2))
            p.setBrush(QBrush(QColor("#f39c12") if (st and st["pressed"]) else QBrush(QColor(T["box"])).color()))
            p.drawEllipse(QPointF(8, 40), 5, 5)
            p.drawLine(13, 40, 20, 40)
        if t == "MCB3":
            p.setPen(QPen(fg, 1))
            p.setFont(font(9, True))
            p.drawText(QRectF(100, 22, 24, 14), Qt.AlignmentFlag.AlignCenter, "I>")

    def _body_jog(self, p, fg):
        """Çift yollu buton: üstte NC (1-2), altta NO (3-4), kesikli çizgi mekanik bağlantı."""
        st = self.st
        pressed = bool(st and st["pressed"])
        nc_closed = (not pressed) and not (st and st["nc_wait"] > 0)
        for y, a, b, closed, nc in ((20, "1", "2", nc_closed, True), (60, "3", "4", pressed, False)):
            p.setPen(QPen(self.tc(a), 3)); p.drawLine(0, y, 15, y)
            p.setPen(QPen(self.tc(b), 3)); p.drawLine(45, y, 60, y)
            p.setPen(QPen(self.tc(a) if (closed and self.sim_on) else fg, 2))
            p.drawLine(15, y, 45, y) if closed else p.drawLine(15, y, 45, y - 10)
            if nc:
                p.setPen(QPen(QColor("#e74c3c"), 2))
                p.drawLine(20, y + 8, 40, y - 8)
        p.setPen(QPen(fg, 1, Qt.PenStyle.DashLine))
        p.drawLine(30, 10, 30, 56)
        hy = 4 if pressed else -2
        p.setPen(QPen(fg, 2))
        p.drawLine(30, hy, 30, 10)
        p.drawLine(22, hy, 38, hy)

    def _labels(self, p):
        t, sp = self.type, self.spec
        two = sp.w == 60 and sp.h == 60
        x0, y0 = (2, 52) if two else (sp.w + 6, 24)
        p.setPen(QPen(QColor(T["tag"]), 1))
        p.setFont(font(11, True))
        if self.tag:
            p.drawText(x0, y0, self.tag)
        p.setFont(font(9))
        line = y0 + 11
        extra = []
        if t == "TIMER":
            rem = self.st and self.timer_value - self.st["elapsed"]
            extra.append(f"{self.timer_mode} {self.timer_value:g}s" +
                         (f" ⏱{max(rem, 0):.1f}" if self.st and self.st["on"] and not self.st["done"]
                          and self.timer_mode == "TON" else ""))
        elif t == "COUNTER":
            extra.append(f"{self.st['count'] if self.st else 0}/{self.preset}")
        elif t in PROTECT1 or t in PROTECT3:
            extra.append(f"{self.rating:g}A" + (" TRIP" if self.st and self.st["tripped"] else
                                               (" OFF" if self.st and self.st["off"] else "")))
        elif t in LOADS1 or t == "MOTOR3":
            extra.append(f"{self.v_rated:g}V")
            if self.sim_on and self.st and self.st["v"] > 0:
                extra[-1] += f" ({self.st['v']:.0f}V)"
        if self.xref:
            extra.append(self.xref)
        p.setPen(QColor("#d35400"))
        for s in extra:
            p.drawText(x0, line, s)
            line += 10
        if SymbolItem.show_terms:
            p.setPen(QColor(T["gray"]))
            p.setFont(font(7))
            for n, (tx, ty) in sp.terms.items():
                if sp.rot and self.rot:
                    tx, ty = rot_pt(tx, ty, self.rot)
                lab = (getattr(self, "pins", None) or sp.tl).get(n, n)
                if two:
                    px = tx + 3 if tx < 30 else tx - 12
                    p.drawText(QPointF(px, ty - 4 if abs(ty - 20) < 5 else ty + (10 if ty < 30 else -3)), lab)
                else:
                    p.drawText(QPointF(tx + 3, ty + (10 if ty == 0 else -3)), lab)
