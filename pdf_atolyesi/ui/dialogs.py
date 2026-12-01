"""Diyaloglar: mevcut metni düzenleme (önizlemeli), PDF birleştirme sırası, metin girişi."""
from __future__ import annotations

from pathlib import Path

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QColor, QImage, QPixmap
from PySide6.QtWidgets import (QAbstractItemView, QColorDialog, QComboBox, QDialog,
                               QDialogButtonBox, QDoubleSpinBox, QFileDialog, QFormLayout,
                               QHBoxLayout, QLabel, QLineEdit, QListWidget, QListWidgetItem,
                               QPlainTextEdit, QPushButton, QVBoxLayout)

from ..core import textedit

ALIGN_NAMES = ["Sola hizalı", "Ortalı", "Sağa hizalı"]


def color_button(color: tuple, on_change):
    btn = QPushButton()
    btn.setFixedWidth(60)

    def paint(c):
        q = QColor.fromRgbF(*c)
        btn.setStyleSheet(f"background:{q.name()}; border:1px solid #666; min-height:20px;")
        btn._color = c

    def pick():
        q = QColorDialog.getColor(QColor.fromRgbF(*btn._color), btn, "Renk seçin")
        if q.isValid():
            c = (q.redF(), q.greenF(), q.blueF())
            paint(c)
            on_change(c)

    paint(color)
    btn.clicked.connect(pick)
    btn.set_color = paint
    return btn


class TextEditDialog(QDialog):
    """Mevcut tek satırlık metni değiştirir; kaydetmeden önce önizleme gösterir."""

    def __init__(self, editor_doc, target: textedit.TextTarget, parent=None):
        super().__init__(parent)
        self.setWindowTitle("Metni düzenle")
        self.ed, self.t = editor_doc, target
        self.plan = None
        self.color = target.color
        lay = QVBoxLayout(self)
        form = QFormLayout()
        form.addRow("Eski metin:", QLabel(f"<b>{target.text}</b>"))
        self.new = QLineEdit(target.text)
        self.new.selectAll()
        form.addRow("Yeni metin:", self.new)
        self.font = QComboBox()
        form.addRow("Yazı tipi:", self.font)
        self.size = QDoubleSpinBox()
        self.size.setRange(3, 200)
        self.size.setDecimals(1)
        self.size.setSuffix(" pt")
        self.size.setValue(round(target.size, 1))
        row = QHBoxLayout()
        row.addWidget(self.size)
        self.fit_btn = QPushButton("Alana sığdır")
        row.addWidget(self.fit_btn)
        form.addRow("Punto:", row)
        self.align = QComboBox()
        self.align.addItems(ALIGN_NAMES)
        self.align.setCurrentIndex(target.align)
        form.addRow("Hizalama:", self.align)
        self.colbtn = color_button(self.color, self._set_color)
        form.addRow("Renk:", self.colbtn)
        lay.addLayout(form)
        self.note = QLabel()
        self.note.setWordWrap(True)
        self.note.setStyleSheet("color:#555;")
        lay.addWidget(self.note)
        self.warn = QLabel()
        self.warn.setWordWrap(True)
        lay.addWidget(self.warn)
        lay.addWidget(QLabel("Önizleme (kaydedilecek görünüm):"))
        self.preview = QLabel()
        self.preview.setAlignment(Qt.AlignCenter)
        self.preview.setMinimumHeight(110)
        self.preview.setStyleSheet("background:#fff; border:1px solid #aaa;")
        lay.addWidget(self.preview)
        self.buttons = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        self.buttons.button(QDialogButtonBox.Ok).setText("Uygula")
        self.buttons.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        self.buttons.accepted.connect(self.accept)
        self.buttons.rejected.connect(self.reject)
        lay.addWidget(self.buttons)
        self.resize(560, 460)

        self._timer = QTimer(self, singleShot=True, interval=250)
        self._timer.timeout.connect(self.update_preview)
        self._fonts = []
        self._reload_fonts()
        self.new.textChanged.connect(self._text_changed)
        for w in (self.size, ):
            w.valueChanged.connect(lambda *_: self._timer.start())
        self.font.currentIndexChanged.connect(lambda *_: self._timer.start())
        self.align.currentIndexChanged.connect(lambda *_: self._timer.start())
        self.fit_btn.clicked.connect(self._fit)
        self.update_preview()

    def _set_color(self, c):
        self.color = c
        self._timer.start()

    def _text_changed(self):
        self._reload_fonts()
        self._timer.start()

    def _reload_fonts(self):
        cur = self.font.currentText()
        self._fonts, note = self.ed.font_options(self.t, self.new.text())
        self.font.blockSignals(True)
        self.font.clear()
        for f in self._fonts:
            self.font.addItem(f.label)
        i = self.font.findText(cur)
        self.font.setCurrentIndex(i if i >= 0 else 0)
        self.font.blockSignals(False)
        msg = note
        if self._fonts and "özgün" not in self._fonts[0].label:
            msg = (msg + " " if msg else "") + f"Önerilen yerine geçen yazı tipi: {self._fonts[0].label}."
        self.note.setText(msg)

    def _fit(self):
        if self.plan and not self.plan.fits:
            self.size.setValue(self.plan.suggested_size)

    def update_preview(self):
        ok = self.buttons.button(QDialogButtonBox.Ok)
        if not self._fonts:
            self.warn.setText("<span style='color:#b00'>Yeni metindeki karakterleri içeren bir yazı tipi bulunamadı.</span>")
            ok.setEnabled(False)
            return
        try:
            self.plan = textedit.make_plan(self.t, self.new.text(), self._fonts[self.font.currentIndex()],
                                           self.size.value(), self.align.currentIndex(), self.color)
            _doc, pix = self.ed.preview_text_edit(self.plan)
        except textedit.TextEditError as e:
            self.warn.setText(f"<span style='color:#b00'>{e}</span>")
            self.preview.clear()
            ok.setEnabled(False)
            return
        ok.setEnabled(True)
        if not self.plan.fits:
            self.warn.setText(f"<span style='color:#b36b00'>⚠ Yeni metin alana sığmıyor "
                              f"({self.plan.overflow:.1f} pt taşıyor). Önerilen punto: "
                              f"{self.plan.suggested_size:.1f}. “Alana sığdır” ile küçültebilir "
                              f"ya da böyle uygulayabilirsiniz.</span>")
        else:
            self.warn.setText("<span style='color:#060'>✓ Metin alana sığıyor.</span>")
        img = QImage(pix.samples, pix.width, pix.height, pix.stride, QImage.Format_RGB888).copy()
        pm = QPixmap.fromImage(img)
        if pm.width() > 520:
            pm = pm.scaledToWidth(520, Qt.SmoothTransformation)
        self.preview.setPixmap(pm)


class MergeDialog(QDialog):
    def __init__(self, paths: list[str], parent=None):
        super().__init__(parent)
        self.setWindowTitle("PDF birleştir — sırayı belirleyin")
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Dosyalar yukarıdan aşağıya bu sırayla birleştirilecek. "
                             "Sürükleyerek veya düğmelerle sıralayın."))
        self.list = QListWidget()
        self.list.setDragDropMode(QAbstractItemView.InternalMove)
        lay.addWidget(self.list)
        row = QHBoxLayout()
        for text, fn in (("Dosya ekle…", self._add), ("Yukarı", lambda: self._move(-1)),
                         ("Aşağı", lambda: self._move(1)), ("Listeden çıkar", self._remove)):
            b = QPushButton(text)
            b.clicked.connect(fn)
            row.addWidget(b)
        lay.addLayout(row)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Birleştir")
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        for p in paths:
            self._append(p)
        self.resize(520, 380)

    def _append(self, p):
        it = QListWidgetItem(Path(p).name)
        it.setData(Qt.UserRole, p)
        it.setToolTip(p)
        self.list.addItem(it)

    def _add(self):
        files, _ = QFileDialog.getOpenFileNames(self, "PDF dosyaları seçin", "", "PDF dosyaları (*.pdf)")
        for f in files:
            self._append(f)

    def _move(self, d):
        r = self.list.currentRow()
        if r < 0 or not (0 <= r + d < self.list.count()):
            return
        it = self.list.takeItem(r)
        self.list.insertItem(r + d, it)
        self.list.setCurrentRow(r + d)

    def _remove(self):
        r = self.list.currentRow()
        if r >= 0:
            self.list.takeItem(r)

    def paths(self) -> list[str]:
        return [self.list.item(i).data(Qt.UserRole) for i in range(self.list.count())]


class TextInputDialog(QDialog):
    def __init__(self, title, text="", parent=None):
        super().__init__(parent)
        self.setWindowTitle(title)
        lay = QVBoxLayout(self)
        lay.addWidget(QLabel("Yazı (birden çok satır yazabilirsiniz):"))
        self.edit = QPlainTextEdit(text)
        self.edit.setMinimumSize(360, 90)
        lay.addWidget(self.edit)
        bb = QDialogButtonBox(QDialogButtonBox.Ok | QDialogButtonBox.Cancel)
        bb.button(QDialogButtonBox.Ok).setText("Tamam")
        bb.button(QDialogButtonBox.Cancel).setText("Vazgeç")
        bb.accepted.connect(self.accept)
        bb.rejected.connect(self.reject)
        lay.addWidget(bb)
        self.edit.setFocus()

    def text(self):
        return self.edit.toPlainText().rstrip("\n")
