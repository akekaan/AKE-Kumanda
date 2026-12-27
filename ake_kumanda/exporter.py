"""AKE Kumanda - PDF / SVG şema çıktısı (çerçeve + antet) ve PNG."""
import os
from PyQt6.QtGui import QPainter, QPen, QColor, QPdfWriter, QPageSize, QPageLayout, QImage
from PyQt6.QtCore import QRectF, QSize, QRect, QMarginsF, Qt

from . import theme
from .items import font

PAPER = {"A4": (297, 210, QPageSize.PageSizeId.A4), "A3": (420, 297, QPageSize.PageSizeId.A3)}
U = 10          # çizim birimi: 0,1 mm


def _draw_sheet(painter, scene, paper_w, paper_h, meta, page_no, page_total, page_name):
    """Tek sayfayı çizer. Painter birimi 0,1 mm olmalıdır."""
    W, H = paper_w * U, paper_h * U
    painter.fillRect(QRectF(0, 0, W, H), QColor("white"))
    pen = QPen(QColor("black"), 5)
    painter.setPen(pen)
    m, ml = 10 * U, 20 * U
    painter.drawRect(QRectF(ml, m, W - ml - m, H - 2 * m))
    painter.setPen(QPen(QColor("black"), 2))
    painter.drawRect(QRectF(ml - 3 * U, m - 3 * U, W - ml - m + 6 * U, H - 2 * m + 6 * U))
    # antet
    tw, th = 180 * U, 36 * U
    tx, ty = W - m - tw, H - m - th
    painter.setPen(QPen(QColor("black"), 4))
    painter.drawRect(QRectF(tx, ty, tw, th))
    painter.drawLine(int(tx), int(ty + th / 2), int(tx + tw), int(ty + th / 2))
    painter.drawLine(int(tx + tw * 0.62), int(ty), int(tx + tw * 0.62), int(ty + th))
    painter.setPen(QColor("black"))
    painter.setFont(font(40, True))
    painter.drawText(QRectF(tx + 3 * U, ty, tw * 0.6, th / 2), Qt.AlignmentFlag.AlignVCenter, meta.get("title", ""))
    painter.setFont(font(28))
    painter.drawText(QRectF(tx + 3 * U, ty + th / 2, tw * 0.6, th / 2), Qt.AlignmentFlag.AlignVCenter,
                     f"{meta.get('company', '')}   {page_name}")
    rx = tx + tw * 0.62 + 2 * U
    painter.setFont(font(26))
    lines = [f"Çizen: {meta.get('drawn', '')}", f"Kontrol: {meta.get('checked', '')}",
             f"Tarih: {meta.get('date', '')}   Rev: {meta.get('rev', '')}", f"Sayfa: {page_no} / {page_total}"]
    for i, s in enumerate(lines):
        painter.drawText(QRectF(rx, ty + i * th / 4, tw * 0.38 - 3 * U, th / 4), Qt.AlignmentFlag.AlignVCenter, s)
    # devre
    area = QRectF(ml + 3 * U, m + 3 * U, W - ml - m - 6 * U, H - 2 * m - th - 8 * U)
    cfg = scene.cfg
    src = QRectF(0, 0, cfg["width"], cfg["height"]).united(scene.itemsBoundingRect()).adjusted(-10, -30, 10, 10)
    scene.render(painter, area, src, Qt.AspectRatioMode.KeepAspectRatio)


def export_sheets(scenes, names, path, fmt, paper, meta):
    """fmt: 'pdf' veya 'svg'. SVG'de her sayfa ayrı dosya olur. Yazılan dosyaların listesini döndürür."""
    pw, ph, pid = PAPER[paper]
    old_theme = dict(theme.T)
    theme.set_theme("light")
    for sc in scenes:
        sc.export_mode = True
        sc.clearSelection()
    written = []
    try:
        if fmt == "pdf":
            w = QPdfWriter(path)
            w.setPageSize(QPageSize(pid))
            w.setPageOrientation(QPageLayout.Orientation.Landscape)
            w.setPageMargins(QMarginsF(0, 0, 0, 0))
            w.setResolution(300)
            painter = QPainter(w)
            k = w.resolution() / 25.4 / U
            for i, sc in enumerate(scenes):
                if i:
                    w.newPage()
                painter.save()
                painter.scale(k, k)
                _draw_sheet(painter, sc, pw, ph, meta, i + 1, len(scenes), names[i])
                painter.restore()
            painter.end()
            written.append(path)
        else:
            from PyQt6.QtSvg import QSvgGenerator
            base, ext = os.path.splitext(path)
            for i, sc in enumerate(scenes):
                fn = path if len(scenes) == 1 else f"{base}_s{i + 1}{ext or '.svg'}"
                g = QSvgGenerator()
                g.setFileName(fn)
                g.setSize(QSize(pw * U, ph * U))
                g.setViewBox(QRect(0, 0, pw * U, ph * U))
                g.setResolution(254)
                g.setTitle(meta.get("title", "AKE Kumanda"))
                painter = QPainter(g)
                _draw_sheet(painter, sc, pw, ph, meta, i + 1, len(scenes), names[i])
                painter.end()
                written.append(fn)
    finally:
        for sc in scenes:
            sc.export_mode = False
        theme.T.clear()
        theme.T.update(old_theme)
    return written


def export_png(scene, path):
    scene.export_mode = True
    scene.clearSelection()
    old = dict(theme.T)
    theme.set_theme("light")
    try:
        cfg = scene.cfg
        rect = QRectF(0, 0, cfg["width"], cfg["height"]).united(scene.itemsBoundingRect()).adjusted(-10, -30, 10, 10)
        img = QImage(int(rect.width() * 2), int(rect.height() * 2), QImage.Format.Format_ARGB32)
        img.fill(QColor("white"))
        p = QPainter(img)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        scene.render(p, QRectF(img.rect()), rect)
        p.end()
        return img.save(path)
    finally:
        scene.export_mode = False
        theme.T.clear()
        theme.T.update(old)
