"""Sayfa üzerinde, Adobe benzeri yerinde metin düzenleme.

Kullanıcı bir yazı kutusuna tıklar; yazı aynı konumda, aynı yazı tipi ve puntoda
düzenlenebilir hâle gelir. Üstte kayan biçim çubuğu (yazı tipi, punto, kalın,
italik, renk, hizalama) çıkar. Ctrl+Enter / Tamam / dışarı tıklama kaydeder, Esc vazgeçer.
Görünen satır kırılımları aynen PDF'e yazılır (ne görüyorsanız o).
"""
from __future__ import annotations

from PySide6.QtCore import QPointF, QRectF, Qt, QTimer
from PySide6.QtGui import (QColor, QFont, QFontDatabase, QFontMetricsF, QKeySequence, QPen,
                           QTextBlockFormat, QTextCursor, QTextOption)
from PySide6.QtWidgets import (QButtonGroup, QComboBox, QDoubleSpinBox, QFrame, QGraphicsRectItem,
                               QGraphicsTextItem, QHBoxLayout, QLabel, QMessageBox, QPushButton,
                               QToolButton, QVBoxLayout)

from ..core import textblocks as tb
from ..core.textedit import TextEditError
from .dialogs import color_button

FAMILIES = [("orig", "Özgün yazı tipi"), ("sans", "Sans (Arial benzeri)"),
            ("serif", "Serif (Times benzeri)"), ("mono", "Mono (Courier benzeri)")]

_qt_fams: dict = {}


def qt_family_for(choice) -> str:
    key = choice.path or hash(choice.buffer)
    if key not in _qt_fams:
        if choice.path:
            fid = QFontDatabase.addApplicationFont(choice.path)
        else:
            fid = QFontDatabase.addApplicationFontFromData(choice.buffer)
        fams = QFontDatabase.applicationFontFamilies(fid) if fid >= 0 else []
        _qt_fams[key] = fams[0] if fams else "Arial"
    return _qt_fams[key]


class _Editor(QGraphicsTextItem):
    def __init__(self, session):
        super().__init__()
        self.session = session

    def keyPressEvent(self, e):
        if e.key() == Qt.Key_Escape:
            self.session.cancel()
            return
        if e.key() in (Qt.Key_Return, Qt.Key_Enter) and e.modifiers() & Qt.ControlModifier:
            QTimer.singleShot(0, self.session.commit)
            return
        super().keyPressEvent(e)

    def focusOutEvent(self, e):
        super().focusOutEvent(e)
        # biçim çubuğuna geçiş kaydetmez; sayfada başka yere tıklama PageView'da ele alınır


class FormatBar(QFrame):
    def __init__(self, session, parent):
        super().__init__(parent)
        self.s = session
        self.setObjectName("FormatBar")
        self.setStyleSheet("#FormatBar{background:#ffffff; border:1px solid #8a94a6; border-radius:6px;}"
                           "QToolButton{min-width:26px; min-height:24px; font-weight:bold;}"
                           "QToolButton:checked{background:#cfe3ff; border:1px solid #3b82f6;}")
        v = QVBoxLayout(self)
        v.setContentsMargins(6, 4, 6, 4)
        v.setSpacing(2)
        row = QHBoxLayout()
        row.setSpacing(4)
        self.family = QComboBox()
        for key, label in FAMILIES:
            self.family.addItem(label, key)
        self.size = QDoubleSpinBox()
        self.size.setRange(3, 200)
        self.size.setDecimals(1)
        self.size.setSuffix(" pt")
        self.size.setFixedWidth(78)
        self.bold = QToolButton(text="K")
        self.bold.setToolTip("Kalın")
        self.bold.setCheckable(True)
        self.italic = QToolButton(text="İ")
        self.italic.setToolTip("İtalik")
        self.italic.setCheckable(True)
        f = self.italic.font(); f.setItalic(True); self.italic.setFont(f)
        self.color = color_button((0, 0, 0), self._color)
        self.color.setFixedWidth(30)
        self.color.setToolTip("Renk")
        self.aligns = QButtonGroup(self)
        al = []
        for i, (t, tip) in enumerate((("⯇", "Sola hizala"), ("≡", "Ortala"), ("⯈", "Sağa hizala"))):
            b = QToolButton(text=t)
            b.setToolTip(tip)
            b.setCheckable(True)
            self.aligns.addButton(b, i)
            al.append(b)
        self.fit = QPushButton("Sığdır")
        self.fit.setToolTip("Puntoyu alana sığacak kadar küçült")
        self.ok = QPushButton("Tamam")
        self.ok.setToolTip("Kaydet (Ctrl+Enter)")
        self.ok.setStyleSheet("QPushButton{background:#1d4ed8;color:white;padding:3px 10px;border-radius:4px;}")
        self.cancel = QPushButton("Vazgeç")
        self.cancel.setToolTip("Değişiklikleri at (Esc)")
        for w in (self.family, self.size, self.bold, self.italic, self.color, *al, self.fit, self.ok, self.cancel):
            row.addWidget(w)
        v.addLayout(row)
        self.warn = QLabel("")
        self.warn.setStyleSheet("color:#9a5b00;")
        self.warn.setWordWrap(True)
        v.addWidget(self.warn)

        self.family.currentIndexChanged.connect(lambda *_: self.s.style_changed())
        self.size.valueChanged.connect(lambda *_: self.s.style_changed())
        self.bold.toggled.connect(lambda *_: self.s.style_changed())
        self.italic.toggled.connect(lambda *_: self.s.style_changed())
        self.aligns.idClicked.connect(lambda *_: self.s.style_changed())
        self.fit.clicked.connect(self.s.fit)
        self.ok.clicked.connect(self.s.commit)
        self.cancel.clicked.connect(self.s.cancel)
        self._col = (0, 0, 0)

    def _color(self, c):
        self._col = c
        self.s.style_changed()

    def load(self, st: tb.Style):
        for w in (self.family, self.size, self.bold, self.italic):
            w.blockSignals(True)
        self.family.setCurrentIndex(0)
        self.size.setValue(st.size)
        self.bold.setChecked(st.bold)
        self.italic.setChecked(st.italic)
        self.aligns.button(st.align).setChecked(True)
        self._col = st.color
        self.color.set_color(st.color)
        for w in (self.family, self.size, self.bold, self.italic):
            w.blockSignals(False)

    def style(self) -> tb.Style:
        return tb.Style(self.family.currentData(), self.size.value(), self.bold.isChecked(),
                        self.italic.isChecked(), self._col, max(0, self.aligns.checkedId()))


class InlineSession:
    """Bir paragrafın sayfada düzenlenmesi."""

    def __init__(self, view, para, click_scene: QPointF | None = None):
        self.view = view
        self.ed = view.doc
        self.para = para
        self.z = view.zoom
        self.active = True
        self.style0 = tb.default_style(para)
        self.width_pt = tb.default_width(para)
        sc = view.scene()
        from .page_view import ParaBox
        for it in sc.items():
            if isinstance(it, ParaBox) and it.para.index == para.index:
                it.setVisible(False)
        # özgün yazıyı örten zemin
        r = para.bbox + (-1.2, -1.2, 1.2, 1.2)
        self.mask = QGraphicsRectItem(QRectF(r.x0 * self.z, r.y0 * self.z, r.width * self.z, r.height * self.z))
        self.mask.setBrush(view.background_at(para.bbox))
        self.mask.setPen(Qt.NoPen)
        self.mask.setZValue(20)
        sc.addItem(self.mask)
        self.frame = QGraphicsRectItem()
        self.frame.setPen(QPen(QColor(29, 78, 216), 1.5, Qt.DashLine))
        self.frame.setZValue(22)
        sc.addItem(self.frame)
        self.item = _Editor(self)
        self.item.setZValue(21)
        self.item.setTextInteractionFlags(Qt.TextEditorInteraction)
        self.item.document().setDocumentMargin(0)
        self.item.setPlainText(para.text)
        sc.addItem(self.item)
        self.bar = FormatBar(self, view.viewport())
        self.bar.load(self.style0)
        self.bar.show()
        self._apply_style()
        self.item.document().contentsChanged.connect(self._changed)
        self.item.setFocus()
        cur = self.item.textCursor()
        if click_scene is not None:
            local = self.item.mapFromScene(click_scene)
            pos = self.item.document().documentLayout().hitTest(local, Qt.FuzzyHit)
            cur.setPosition(max(0, pos))
        else:
            cur.movePosition(QTextCursor.End)
        self.item.setTextCursor(cur)
        view.horizontalScrollBar().valueChanged.connect(self._place_bar)
        view.verticalScrollBar().valueChanged.connect(self._place_bar)
        self._changed()

    # -------------------------------------------------------------- görünüm
    def _font_choice(self, st, text):
        return tb.resolve_font(self.ed.doc, self.ed.doc[self.para.page_no], self.para, st, text)[0]

    def _apply_style(self):
        st = self.bar.style()
        text = self.item.toPlainText()
        choice = self._font_choice(st, text)
        f = QFont(qt_family_for(choice))
        f.setPixelSize(max(1, round(st.size * self.z)))
        f.setBold(st.bold)
        f.setItalic(st.italic)
        f.setHintingPreference(QFont.PreferNoHinting)
        f.setKerning(False)
        self.item.setFont(f)
        self.item.setDefaultTextColor(QColor.fromRgbF(*st.color))
        opt = QTextOption()
        opt.setAlignment({0: Qt.AlignLeft, 1: Qt.AlignHCenter, 2: Qt.AlignRight}[st.align])
        opt.setWrapMode(QTextOption.WrapAtWordBoundaryOrAnywhere)
        self.item.document().setDefaultTextOption(opt)
        gap = (self.para.line_gap * st.size / self.para.size) if self.para.multi else st.size * 1.2
        cur = QTextCursor(self.item.document())
        cur.select(QTextCursor.Document)
        bf = QTextBlockFormat()
        bf.setLineHeight(gap * self.z, QTextBlockFormat.LineHeightTypes.FixedHeight.value)
        bf.setAlignment(opt.alignment())
        self.item.document().blockSignals(True)
        cur.mergeBlockFormat(bf)
        self.item.document().blockSignals(False)
        W = self.width_pt * self.z
        self.item.setTextWidth(W)
        p = self.para
        if st.align == 0:
            x = p.bbox.x0 * self.z
        elif st.align == 2:
            x = p.bbox.x1 * self.z - W
        else:
            x = (p.bbox.x0 + p.bbox.x1) / 2 * self.z - W / 2
        # ilk satırın taban çizgisini PDF'teki taban çizgisine oturt
        lay = self.item.document().firstBlock().layout()
        if lay is not None and lay.lineCount():
            ln = lay.lineAt(0)
            base = ln.y() + ln.ascent() + (ln.height() - ln.ascent() - ln.descent()
                                            if ln.height() > ln.ascent() + ln.descent() else 0)
        else:
            base = QFontMetricsF(f).ascent()
        self.item.setPos(x, p.first_baseline * self.z - base)
        self._place_bar()

    def _place_bar(self):
        if not self.active:
            return
        r = self.item.mapRectToScene(self.item.boundingRect()) | self.mask.rect()
        self.frame.setRect(r.adjusted(-3, -3, 3, 3))
        vp = self.view.mapFromScene(r.topLeft())
        self.bar.adjustSize()
        y = vp.y() - self.bar.height() - 8
        if y < 2:
            bottom = self.view.mapFromScene(r.bottomLeft()).y()
            y = bottom + 8
        x = max(2, min(vp.x(), self.view.viewport().width() - self.bar.width() - 2))
        self.bar.move(x, y)

    def lines(self) -> list[str]:
        out = []
        doc = self.item.document()
        b = doc.firstBlock()
        while b.isValid():
            lay = b.layout()
            t = b.text()
            if lay is None or lay.lineCount() == 0:
                out.append(t)
            else:
                for i in range(lay.lineCount()):
                    ln = lay.lineAt(i)
                    out.append(t[ln.textStart(): ln.textStart() + ln.textLength()].rstrip())
            b = b.next()
        while len(out) > 1 and not out[-1].strip():
            out.pop()
        return out

    def _plan(self):
        return self.ed.plan_paragraph(self.para, self.lines(), self.bar.style())

    def _changed(self):
        if not self.active:
            return
        try:
            pl = self._plan()
        except Exception as e:  # noqa
            self.bar.warn.setText(str(e))
            return
        msgs = []
        if pl.overflow > 0.5:
            msgs.append(f"⚠ Yazı alanın dışına {pl.overflow:.1f} pt taşıyor.")
        if pl.collisions:
            msgs.append("⚠ Alttaki/yandaki yazıyla çakışıyor: “" + pl.collisions[0] + "”. "
                        "“Sığdır” ile küçültebilir ya da metni kısaltabilirsiniz.")
        if "özgün" not in pl.font.label:
            name = pl.font.label.split(" (")[0].replace("-Regular", "")
            self.bar.family.setToolTip(f"Kaydedilecek yazı tipi: {name}\n{pl.note}".strip())
        self.bar.warn.setText("\n".join(msgs))
        self.bar.warn.setVisible(bool(msgs))
        self.bar.fit.setVisible(bool(pl.overflow > 0.5 or pl.collisions))
        self._place_bar()

    def style_changed(self):
        self._apply_style()
        self._changed()

    def fit(self):
        st = self.bar.style()
        size = st.size
        for _ in range(60):
            size = round(size - 0.25, 2)
            if size < 4:
                break
            self.bar.size.blockSignals(True)
            self.bar.size.setValue(size)
            self.bar.size.blockSignals(False)
            self._apply_style()
            pl = self._plan()
            if pl.overflow <= 0.5 and not pl.collisions and len(pl.lines) <= max(1, len(self.para.lines)):
                break
        self._changed()

    # ------------------------------------------------------------ bitirme
    def _finish(self):
        if not self.active:
            return
        self.active = False
        try:
            self.view.horizontalScrollBar().valueChanged.disconnect(self._place_bar)
            self.view.verticalScrollBar().valueChanged.disconnect(self._place_bar)
        except (RuntimeError, TypeError):
            pass
        self.bar.hide()
        self.bar.deleteLater()
        sc = self.view.scene()
        for it in (self.item, self.mask, self.frame):
            if it.scene() is sc:
                sc.removeItem(it)
        self.view.session = None

    def cancel(self):
        self._finish()
        self.view.refresh()

    def commit(self) -> bool:
        if not self.active:
            return False
        st = self.bar.style()
        lines = self.lines()
        if self.item.toPlainText() == self.para.text and st == self.style0:
            self.cancel()
            return False
        try:
            plan = self.ed.plan_paragraph(self.para, lines, st)
            self._finish()
            self.ed.apply_paragraph_edit(plan)
            w = self.view.window()
            if hasattr(w, "status"):
                w.status.showMessage("Metin güncellendi (Ctrl+Z ile geri alabilirsiniz)", 5000)
            return True
        except TextEditError as e:
            self._finish()
            self.view.refresh()
            QMessageBox.warning(self.view.window(), "Metni düzenle", str(e))
            return False
