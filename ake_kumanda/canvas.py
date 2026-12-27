"""AKE Kumanda - sahne (CircuitScene), çalışma alanı (WorkCanvas) ve mini harita."""
from PyQt6.QtWidgets import QGraphicsScene, QGraphicsView, QGraphicsPathItem
from PyQt6.QtGui import QColor, QPen, QBrush, QPainter, QPainterPath
from PyQt6.QtCore import Qt, QRectF, QPointF

from .catalog import GRID, WIRES, SPECS
from .items import SymbolItem, MoveCommand, snap, font
from .project import new_page
from .theme import T


class CircuitScene(QGraphicsScene):
    def __init__(self, canvas, cfg=None):
        super().__init__(canvas)
        self.canvas = canvas
        self.cfg = {}
        self.export_mode = False
        self.flow_on, self.flow_phase = True, 0.0
        self.junctions = []
        self.wire_labels = []
        self.configure(cfg or new_page())

    def configure(self, cfg):
        self.cfg = {k: v for k, v in cfg.items() if k != "items"}
        self.setSceneRect(0, 0, cfg["width"], cfg["height"])
        self.update()

    def sym_items(self):
        return [i for i in self.items() if isinstance(i, SymbolItem)]

    def update_junctions(self):
        cnt, items = {}, self.sym_items()
        for it in items:
            pts = it.term_points()
            if it.type in WIRES:
                for k in ("1", "2"):
                    cnt[pts[k]] = cnt.get(pts[k], 0) + 1
            elif it.type == "NODE":
                cnt[pts["1"]] = cnt.get(pts["1"], 0) + 3
            else:
                for q in pts.values():
                    cnt[q] = cnt.get(q, 0) + 1
        for it in items:
            if it.type in WIRES:
                for ip in it.interior():
                    if ip in cnt:
                        cnt[ip] += 2
        self.junctions = [q for q, c in cnt.items() if c >= 3]
        self.update()

    def drawBackground(self, painter, rect):
        if self.export_mode:
            painter.fillRect(rect, QColor("white"))
        else:
            painter.fillRect(rect, QColor(T["bg"]))
            left = int(rect.left()) - (int(rect.left()) % GRID)
            top = int(rect.top()) - (int(rect.top()) % GRID)
            painter.setPen(QPen(QColor(T["grid"]), 1))
            for x in range(left, int(rect.right()) + GRID, GRID):
                painter.drawLine(x, int(rect.top()), x, int(rect.bottom()))
            for y in range(top, int(rect.bottom()) + GRID, GRID):
                painter.drawLine(int(rect.left()), y, int(rect.right()), y)
        painter.setFont(font(13, True))
        for b in self.cfg.get("bars", []):
            col = QColor(b.get("color", "#e74c3c"))
            painter.setPen(QPen(col, 5))
            if b["orient"] == "V":
                painter.drawLine(b["pos"], b["start"], b["pos"], b["end"])
                pos_x = b["pos"] - 10 if b["pos"] < self.cfg["width"] / 2 else b["pos"] - 190
                al = Qt.AlignmentFlag.AlignLeft if b["pos"] < self.cfg["width"] / 2 else Qt.AlignmentFlag.AlignRight
                painter.drawText(QRectF(pos_x, b["start"] - 28, 200, 22), al | Qt.AlignmentFlag.AlignVCenter, b["name"])
            else:
                painter.drawLine(b["start"], b["pos"], b["end"], b["pos"])
                painter.drawText(QRectF(b["start"] - 64, b["pos"] - 10, 58, 20),
                                 Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter, b["name"])

    def drawForeground(self, painter, rect):
        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(QBrush(QColor("black" if self.export_mode else T["fg"])))
        for x, y in self.junctions:
            painter.drawEllipse(QPointF(x, y), 4, 4)
        painter.setPen(QColor("black" if self.export_mode else "#e67e22"))
        for x, y, text in self.wire_labels:
            painter.drawText(QPointF(x + 4, y - 4), text)


class WorkCanvas(QGraphicsView):
    def __init__(self, main, cfg=None):
        super().__init__()
        self.main = main
        self.scene_obj = CircuitScene(self, cfg)
        self.setScene(self.scene_obj)
        self.setRenderHint(QPainter.RenderHint.Antialiasing)
        self.setDragMode(QGraphicsView.DragMode.RubberBandDrag)
        self.setTransformationAnchor(QGraphicsView.ViewportAnchor.AnchorUnderMouse)
        self.setAcceptDrops(True)
        self._press, self._pan, self._wire_start, self._preview = [], None, None, None

    def grid_point(self, e):
        p = self.mapToScene(e.position().toPoint())
        return snap(p.x()), snap(p.y())

    # ---- fare
    def mousePressEvent(self, e):
        m, left = self.main, e.button() == Qt.MouseButton.LeftButton
        if e.button() == Qt.MouseButton.MiddleButton:
            self._pan = e.position().toPoint()
            self.setCursor(Qt.CursorShape.ClosedHandCursor)
            e.accept()
            return
        if left and m.tool == "wire" and not m.simulation_running:
            self._wire_start = self.grid_point(e)
            self._preview = QGraphicsPathItem()
            self._preview.setPen(QPen(QColor("#e67e22"), 2, Qt.PenStyle.DashLine))
            self._preview.setZValue(10)
            self.scene_obj.addItem(self._preview)
            e.accept()
            return
        if left and m.tool == "meter" and m.simulation_running:
            m.meter_click(self.grid_point(e))
            e.accept()
            return
        self._press = [(i, QPointF(i.pos())) for i in self.scene_obj.sym_items()]
        super().mousePressEvent(e)

    def _elbow(self, p0, p1, vfirst):
        path = QPainterPath(QPointF(*p0))
        mid = (p0[0], p1[1]) if vfirst else (p1[0], p0[1])
        path.lineTo(QPointF(*mid))
        path.lineTo(QPointF(*p1))
        return path

    def mouseMoveEvent(self, e):
        if self._pan is not None:
            d = e.position().toPoint() - self._pan
            self._pan = e.position().toPoint()
            self.horizontalScrollBar().setValue(self.horizontalScrollBar().value() - d.x())
            self.verticalScrollBar().setValue(self.verticalScrollBar().value() - d.y())
            return
        if self._wire_start is not None and self._preview is not None:
            vf = bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier)
            self._preview.setPath(self._elbow(self._wire_start, self.grid_point(e), vf))
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if e.button() == Qt.MouseButton.MiddleButton and self._pan is not None:
            self._pan = None
            self.unsetCursor()
            return
        if self._wire_start is not None:
            p0, self._wire_start = self._wire_start, None
            if self._preview is not None:
                self.scene_obj.removeItem(self._preview)
                self._preview = None
            self.main.create_wire_path(self.scene_obj, p0, self.grid_point(e),
                                       bool(e.modifiers() & Qt.KeyboardModifier.ShiftModifier))
            return
        super().mouseReleaseEvent(e)
        if self.main.simulation_running or not self._press:
            self._press = []
            return
        moves = [(i, old, QPointF(i.pos())) for i, old in self._press
                 if i.scene() is self.scene_obj and i.pos() != old]
        self._press = []
        if moves:
            self.main.undo_stack.push(MoveCommand(moves))

    def mouseDoubleClickEvent(self, e):
        m = self.main
        if (not m.simulation_running and e.button() == Qt.MouseButton.LeftButton
                and self.itemAt(e.position().toPoint()) is None):
            pos = self.mapToScene(e.position().toPoint())
            for b in self.scene_obj.cfg.get("bars", []):
                near = abs((pos.x() if b["orient"] == "V" else pos.y()) - b["pos"]) <= 10
                if near or (b["orient"] == "V" and b["start"] - 35 <= pos.y() <= b["start"]
                            and abs(pos.x() - b["pos"]) <= 100):
                    e.accept()
                    m.edit_bars()
                    return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if e.key() == Qt.Key.Key_Escape and self.main.tool != "select":
            self.main.set_tool("select")
            return
        super().keyPressEvent(e)

    def wheelEvent(self, e):
        if e.modifiers() & Qt.KeyboardModifier.ControlModifier:
            self.zoom(1.15 if e.angleDelta().y() > 0 else 1 / 1.15)
        else:
            super().wheelEvent(e)

    def zoom(self, f):
        if 0.25 <= self.transform().m11() * f <= 3:
            self.scale(f, f)

    def fit(self):
        rect = self.scene_obj.itemsBoundingRect().united(QRectF(0, 0, 200, 200)).adjusted(-40, -60, 40, 40)
        self.fitInView(rect, Qt.AspectRatioMode.KeepAspectRatio)

    # ---- kütüphaneden sürükle-bırak
    def dragEnterEvent(self, e):
        if e.mimeData().hasText() and e.mimeData().text()[:4] in ("AKE:", "BLK:"):
            e.acceptProposedAction()

    def dragMoveEvent(self, e):
        self.dragEnterEvent(e)

    def dropEvent(self, e):
        txt = e.mimeData().text()
        if self.main.simulation_running or txt[:4] not in ("AKE:", "BLK:"):
            return
        pos = self.mapToScene(e.position().toPoint())
        if txt.startswith("AKE:"):
            self.main.add_component(txt[4:], pos)
        else:
            self.main.add_block(txt[4:], pos)
        e.acceptProposedAction()


class MiniMap(QGraphicsView):
    def __init__(self, main):
        super().__init__()
        self.main = main
        self.setRenderHint(QPainter.RenderHint.Antialiasing, False)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setVerticalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self.setInteractive(False)
        self.setMinimumHeight(120)

    def attach(self, scene):
        self.setScene(scene)
        self.refit()

    def refit(self):
        if self.scene():
            self.fitInView(self.scene().sceneRect(), Qt.AspectRatioMode.KeepAspectRatio)

    def resizeEvent(self, e):
        super().resizeEvent(e)
        self.refit()

    def drawForeground(self, painter, rect):
        cv = self.main.canvas
        if cv is None:
            return
        vr = cv.mapToScene(cv.viewport().rect()).boundingRect()
        painter.setPen(QPen(QColor("#e74c3c"), 8))
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.drawRect(vr)

    def mousePressEvent(self, e):
        cv = self.main.canvas
        if cv is not None:
            cv.centerOn(self.mapToScene(e.position().toPoint()))
            self.viewport().update()

    mouseMoveEvent = mousePressEvent
