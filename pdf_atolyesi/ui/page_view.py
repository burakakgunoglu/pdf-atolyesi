"""Ortadaki belge görünümü: sayfa görüntüsü + taşınabilir eklemeler + araç etkileşimleri."""
from __future__ import annotations

import pymupdf
from PySide6.QtCore import Qt, QPointF, QRectF, Signal
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QImage, QPainter,
                           QPainterPath, QPen, QPixmap, QBrush)
from PySide6.QtWidgets import (QGraphicsItem, QGraphicsObject, QGraphicsPathItem,
                               QGraphicsPixmapItem, QGraphicsRectItem, QGraphicsScene,
                               QGraphicsView)

from ..core.geometry import to_unrotated, to_display, rect_to_display
from ..core.overlays import ImageOverlay, TextOverlay

TOOLS = ("select", "edit_text", "add_text", "image", "highlight", "pen")

_font_families: dict[str, str] = {}


def qt_family(path: str) -> str:
    if path not in _font_families:
        fid = QFontDatabase.addApplicationFont(path)
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _font_families[path] = fams[0] if fams else "Arial"
    return _font_families[path]


class OverlayItem(QGraphicsObject):
    """Yerel çerçeve: (-W/2,-H/2,W,H) — içerik dik; sayfa dönüşüne göre döndürülür."""
    moved = Signal(int, QPointF)                 # id, yeni merkez (ekran pt)
    resized = Signal(int, QPointF, float, float)  # id, merkez, w, h (pt)
    HANDLE = 10

    def __init__(self, ov, page, zoom):
        super().__init__()
        self.ov, self.zoom = ov, zoom
        self.W, self.H = ov.w * zoom, ov.h * zoom
        c = to_display(page, (ov.cx, ov.cy))
        self.setPos(c.x * zoom, c.y * zoom)
        self.setRotation((page.rotation - ov.rot) % 360)
        self.setFlags(QGraphicsItem.ItemIsMovable | QGraphicsItem.ItemIsSelectable |
                      QGraphicsItem.ItemIsFocusable)
        self.setCursor(Qt.SizeAllCursor)
        self.setZValue(10)
        self._img = None
        if isinstance(ov, ImageOverlay):
            self._img = QImage.fromData(ov.data)
        self._resizing = False
        self._press_pos = None

    def boundingRect(self):
        return QRectF(-self.W / 2 - 6, -self.H / 2 - 6, self.W + 12, self.H + 12)

    def _frame(self):
        return QRectF(-self.W / 2, -self.H / 2, self.W, self.H)

    def _handle(self):
        f = self._frame()
        return QRectF(f.right() - self.HANDLE / 2, f.bottom() - self.HANDLE / 2, self.HANDLE, self.HANDLE)

    def paint(self, p: QPainter, opt, widget=None):
        f = self._frame()
        p.setRenderHint(QPainter.Antialiasing)
        p.setRenderHint(QPainter.SmoothPixmapTransform)
        if self._img is not None:
            p.drawImage(f, self._img)
        else:
            ov: TextOverlay = self.ov
            font = QFont(qt_family(ov.font() and ov.fontpath))
            font.setPixelSize(max(1, round(ov.fontsize * self.zoom)))
            p.setFont(font)
            p.setPen(QColor.fromRgbF(*ov.color))
            fm = QFontMetricsF(font)
            lh = ov.fontsize * TextOverlay.LINE * self.zoom
            for i, line in enumerate(ov.text.split("\n")):
                lw = fm.horizontalAdvance(line)
                x = f.left() + 2 * self.zoom
                if ov.align == 1:
                    x = f.center().x() - lw / 2
                elif ov.align == 2:
                    x = f.right() - 2 * self.zoom - lw
                y = f.top() + i * lh + fm.ascent()
                p.drawText(QPointF(x, y + 1), line)
        if self.isSelected():
            p.setPen(QPen(QColor(0, 120, 215), 1, Qt.DashLine))
            p.setBrush(Qt.NoBrush)
            p.drawRect(f)
            if self._img is not None:
                p.setBrush(QColor(0, 120, 215))
                p.drawRect(self._handle())

    def mousePressEvent(self, e):
        if self._img is not None and self.isSelected() and self._handle().adjusted(-4, -4, 4, 4).contains(e.pos()):
            self._resizing = True
            self._anchor = self.mapToScene(self._frame().topLeft())
            self._ratio = self.H / self.W if self.W else 1
            e.accept()
            return
        self._press_pos = self.pos()
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        if self._resizing:
            # sol üst köşe sabit; oran korunur
            local_anchor = self.mapFromScene(self._anchor)
            nw = max(12.0, e.pos().x() - local_anchor.x())
            self.prepareGeometryChange()
            self.W, self.H = nw, nw * self._ratio
            new_center_local = local_anchor + QPointF(self.W / 2, self.H / 2)
            self.setPos(self.mapToScene(new_center_local))
            # çerçeve merkezli olduğu için konum düzeltildi
            self.update()
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        if self._resizing:
            self._resizing = False
            z = self.zoom
            self.resized.emit(self.ov.id, QPointF(self.pos().x() / z, self.pos().y() / z), self.W / z, self.H / z)
            return
        super().mouseReleaseEvent(e)
        if self._press_pos is not None and self.pos() != self._press_pos:
            z = self.zoom
            self.moved.emit(self.ov.id, QPointF(self.pos().x() / z, self.pos().y() / z))
        self._press_pos = None


class ParaBox(QGraphicsRectItem):
    """“Metni düzenle” aracında her yazı kutusu."""

    def __init__(self, rect, para):
        super().__init__(rect)
        self.para = para
        self.setPen(QPen(QColor(59, 130, 246, 150), 1, Qt.DashLine))
        self.setBrush(Qt.NoBrush)
        self.setAcceptHoverEvents(True)
        self.setZValue(6)
        self.setCursor(Qt.IBeamCursor)
        self.setToolTip("Düzenlemek için tıklayın")

    def hoverEnterEvent(self, e):
        self.setBrush(QColor(59, 130, 246, 35))
        self.setPen(QPen(QColor(29, 78, 216), 1.5))

    def hoverLeaveEvent(self, e):
        self.setBrush(Qt.NoBrush)
        self.setPen(QPen(QColor(59, 130, 246, 150), 1, Qt.DashLine))


class PageView(QGraphicsView):
    editTextAt = Signal(int, QPointF)       # sayfa, döndürülmemiş nokta
    addTextAt = Signal(int, QPointF)        # sayfa, ekran noktası
    placeImageAt = Signal(int, QPointF)
    highlightRect = Signal(int, QRectF)     # döndürülmemiş dikdörtgen
    inkStroke = Signal(int, list)           # döndürülmemiş noktalar
    widgetClicked = Signal(int, QPointF)
    overlayMoved = Signal(int, QPointF)
    overlayResized = Signal(int, QPointF, float, float)
    overlaySelected = Signal(object)        # id veya None
    overlayDoubleClicked = Signal(int)
    zoomRequested = Signal(int)             # +1 / -1

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setScene(QGraphicsScene(self))
        self.setRenderHints(QPainter.Antialiasing | QPainter.SmoothPixmapTransform)
        self.setBackgroundBrush(QColor(90, 94, 100))
        self.setAlignment(Qt.AlignHCenter | Qt.AlignTop)
        self.doc = None
        self.page_no = 0
        self.zoom = 1.0
        self.tool = "select"
        self._pix_cache = {}
        self._drag_start = None
        self._temp_item = None
        self._ink_pts = []
        self._search_rects = []
        self._selected_id = None
        self.session = None
        self.scene().selectionChanged.connect(self._sel_changed)

    # ---------------------------------------------------------------- çizim
    def set_document(self, doc, page_no=0):
        self.doc = doc
        self.page_no = page_no
        self._pix_cache.clear()
        self.refresh()

    def set_tool(self, tool):
        self.tool = tool
        cur = {"select": Qt.ArrowCursor, "edit_text": Qt.IBeamCursor, "add_text": Qt.IBeamCursor,
               "image": Qt.CrossCursor, "highlight": Qt.CrossCursor, "pen": Qt.CrossCursor}[tool]
        self.viewport().setCursor(cur)
        self.refresh()

    def page(self):
        return self.doc.doc[self.page_no]

    def _render(self):
        dpr = self.devicePixelRatioF()
        key = (id(self.doc._data), self.page_no, round(self.zoom, 3), dpr)
        if key not in self._pix_cache:
            self._pix_cache.clear()
            pg = self.page()
            pm = pg.get_pixmap(matrix=pymupdf.Matrix(self.zoom * dpr, self.zoom * dpr), annots=True)
            img = QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format_RGB888).copy()
            qp = QPixmap.fromImage(img)
            qp.setDevicePixelRatio(dpr)
            self._pix_cache[key] = qp
        return self._pix_cache[key]

    def end_session(self, commit=True):
        if self.session is not None and self.session.active:
            if commit:
                self.session.commit()
            else:
                self.session._finish()

    def background_at(self, rect) -> QColor:
        """Yazının çevresindeki zemin rengi (hücre rengi korunsun diye)."""
        img = self._render().toImage()
        k = self.zoom * self.devicePixelRatioF()
        r = rect_to_display(self.page(), rect)
        pts = []
        for t in (0.1, 0.3, 0.5, 0.7, 0.9):
            x = r.x0 + r.width * t
            pts += [(x, r.y0 - 1.5), (x, r.y1 + 1.5)]
        pts += [(r.x0 - 1.5, (r.y0 + r.y1) / 2), (r.x1 + 1.5, (r.y0 + r.y1) / 2)]
        cols = []
        for x, y in pts:
            px, py = int(x * k), int(y * k)
            if 0 <= px < img.width() and 0 <= py < img.height():
                c = img.pixelColor(px, py)
                cols.append((c.red(), c.green(), c.blue()))
        if not cols:
            return QColor(255, 255, 255)
        cols.sort(key=lambda c: sum(c))
        m = cols[len(cols) // 2]
        return QColor(*m)

    def refresh(self):
        if self.session is not None and self.session.active:
            self.session._finish()
        sc = self.scene()
        sc.blockSignals(True)
        sc.clear()
        self._temp_item = None
        if not self.doc:
            sc.blockSignals(False)
            return
        self.page_no = max(0, min(self.page_no, self.doc.page_count - 1))
        pg = self.page()
        pix = QGraphicsPixmapItem(self._render())
        pix.setZValue(0)
        sc.addItem(pix)
        r = pg.rect
        sc.setSceneRect(QRectF(-20, -20, r.width * self.zoom + 40, r.height * self.zoom + 40))
        for rr in self._search_rects:
            d = rect_to_display(pg, rr)
            it = sc.addRect(QRectF(d.x0 * self.zoom, d.y0 * self.zoom, d.width * self.zoom, d.height * self.zoom),
                            QPen(QColor(255, 120, 0), 2), QBrush(QColor(255, 160, 0, 70)))
            it.setZValue(5)
        if self.tool == "edit_text":
            for p in self.doc.paragraphs(self.page_no):
                d = rect_to_display(pg, p.bbox + (-1.5, -1.5, 1.5, 1.5))
                sc.addItem(ParaBox(QRectF(d.x0 * self.zoom, d.y0 * self.zoom,
                                          d.width * self.zoom, d.height * self.zoom), p))
        interactive = self.tool in ("select", "add_text", "image")
        for ov in self.doc.overlays[self.page_no]:
            it = OverlayItem(ov, pg, self.zoom)
            if not interactive:
                it.setFlags(QGraphicsItem.GraphicsItemFlag(0))
                it.setAcceptedMouseButtons(Qt.NoButton)
                it.setCursor(self.viewport().cursor())
            it.moved.connect(self.overlayMoved)
            it.resized.connect(self.overlayResized)
            sc.addItem(it)
            if ov.id == self._selected_id and interactive:
                it.setSelected(True)
        sc.blockSignals(False)

    def set_search_rects(self, rects):
        self._search_rects = list(rects)
        self.refresh()

    def selected_overlay_id(self):
        return self._selected_id

    def select_overlay(self, oid):
        self._selected_id = oid
        self.refresh()

    def _sel_changed(self):
        items = [i for i in self.scene().selectedItems() if isinstance(i, OverlayItem)]
        self._selected_id = items[0].ov.id if items else None
        self.overlaySelected.emit(self._selected_id)

    # -------------------------------------------------------------- koordinat
    def _display_pt(self, scene_pt: QPointF) -> pymupdf.Point:
        return pymupdf.Point(scene_pt.x() / self.zoom, scene_pt.y() / self.zoom)

    def _unrot(self, scene_pt: QPointF) -> pymupdf.Point:
        return to_unrotated(self.page(), self._display_pt(scene_pt))

    def _inside(self, scene_pt):
        r = self.page().rect
        x, y = scene_pt.x() / self.zoom, scene_pt.y() / self.zoom
        return 0 <= x <= r.width and 0 <= y <= r.height

    # --------------------------------------------------------------- fare
    def wheelEvent(self, e):
        if e.modifiers() & Qt.ControlModifier:
            self.zoomRequested.emit(1 if e.angleDelta().y() > 0 else -1)
            e.accept()
            return
        super().wheelEvent(e)

    def mousePressEvent(self, e):
        if not self.doc:
            return
        sp = self.mapToScene(e.position().toPoint())
        item = self.itemAt(e.position().toPoint())
        on_overlay = isinstance(item, OverlayItem)
        if self.tool == "edit_text" and e.button() == Qt.LeftButton:
            if self.session is not None and self.session.active:
                if self.session.frame.rect().contains(sp):
                    super().mousePressEvent(e)          # yazı içinde imleç / seçim
                    return
                self.session.commit()                    # dışarı tıklandı: kaydet
                item = self.itemAt(e.position().toPoint())
            box = next((i for i in self.items(e.position().toPoint()) if isinstance(i, ParaBox)), None)
            if box is not None:
                if self.page().rotation == 0:
                    from .inline_edit import InlineSession
                    self.session = InlineSession(self, box.para, sp)
                else:
                    self.editTextAt.emit(self.page_no, QPointF(*self._unrot(sp)))
                return
            if self._inside(sp) and not self.doc.paragraphs(self.page_no):
                self.editTextAt.emit(self.page_no, QPointF(*self._unrot(sp)))
            return
        if e.button() == Qt.LeftButton and self._inside(sp) and not on_overlay:
            pg = self.page_no
            if self.tool == "add_text":
                self.addTextAt.emit(pg, QPointF(*self._display_pt(sp)))
                return
            if self.tool == "image":
                self.placeImageAt.emit(pg, QPointF(*self._display_pt(sp)))
                return
            if self.tool == "select":
                w = self.doc.widget_at(pg, self._unrot(sp))
                if w is not None:
                    self.widgetClicked.emit(pg, QPointF(*self._unrot(sp)))
                    return
            if self.tool == "highlight":
                self._drag_start = sp
                self._temp_item = self.scene().addRect(QRectF(sp, sp), QPen(QColor(200, 160, 0)),
                                                       QBrush(QColor(255, 230, 0, 90)))
                return
            if self.tool == "pen":
                self._ink_pts = [sp]
                path = QPainterPath(sp)
                self._temp_item = QGraphicsPathItem(path)
                self._temp_item.setPen(QPen(QColor(0, 0, 255), 2 * self.zoom))
                self.scene().addItem(self._temp_item)
                return
        super().mousePressEvent(e)

    def mouseMoveEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self.tool == "highlight" and self._drag_start is not None and self._temp_item:
            self._temp_item.setRect(QRectF(self._drag_start, sp).normalized())
            return
        if self.tool == "pen" and self._ink_pts and self._temp_item:
            self._ink_pts.append(sp)
            path = self._temp_item.path()
            path.lineTo(sp)
            self._temp_item.setPath(path)
            return
        super().mouseMoveEvent(e)

    def mouseReleaseEvent(self, e):
        sp = self.mapToScene(e.position().toPoint())
        if self.tool == "highlight" and self._drag_start is not None:
            a, b = self._unrot(self._drag_start), self._unrot(sp)
            self._drag_start = None
            r = pymupdf.Rect(a, b).normalize()
            if r.width > 2 and r.height > 2:
                self.highlightRect.emit(self.page_no, QRectF(r.x0, r.y0, r.width, r.height))
            else:
                self.refresh()
            return
        if self.tool == "pen" and self._ink_pts:
            pts = [tuple(self._unrot(p)) for p in self._ink_pts]
            self._ink_pts = []
            if len(pts) > 1:
                self.inkStroke.emit(self.page_no, pts)
            else:
                self.refresh()
            return
        super().mouseReleaseEvent(e)

    def mouseDoubleClickEvent(self, e):
        if self.session is not None and self.session.active:
            super().mouseDoubleClickEvent(e)
            return
        sp = self.mapToScene(e.position().toPoint())
        item = self.itemAt(e.position().toPoint())
        if isinstance(item, OverlayItem):
            self.overlayDoubleClicked.emit(item.ov.id)
            return
        if self.tool == "edit_text" and self.doc and self._inside(sp):
            self.editTextAt.emit(self.page_no, QPointF(*self._unrot(sp)))
            return
        super().mouseDoubleClickEvent(e)

    def keyPressEvent(self, e):
        if self.session is not None and self.session.active:
            super().keyPressEvent(e)
            return
        if e.key() in (Qt.Key_Delete, Qt.Key_Backspace) and self._selected_id is not None:
            self.doc.remove_overlay(self._selected_id)
            self._selected_id = None
            return
        if e.key() == Qt.Key_PageDown:
            self.window().go_page(self.page_no + 1)
            return
        if e.key() == Qt.Key_PageUp:
            self.window().go_page(self.page_no - 1)
            return
        super().keyPressEvent(e)
