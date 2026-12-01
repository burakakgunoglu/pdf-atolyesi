"""PDF Atölyesi ana penceresi."""
from __future__ import annotations

import os
from pathlib import Path

import pymupdf
from PySide6.QtCore import QPointF, QSize, Qt, QTimer
from PySide6.QtGui import QAction, QActionGroup, QIcon, QImage, QKeySequence, QPixmap
from PySide6.QtPrintSupport import QPrintDialog, QPrinter, QPrintPreviewDialog
from PySide6.QtWidgets import (QAbstractItemView, QCheckBox, QComboBox, QDoubleSpinBox,
                               QFileDialog, QHBoxLayout, QInputDialog, QLabel, QLineEdit,
                               QListWidget, QListWidgetItem, QMainWindow, QMessageBox,
                               QPlainTextEdit, QPushButton, QSplitter, QStackedWidget,
                               QToolBar, QVBoxLayout, QWidget)

from ..core import stamps, textedit
from ..core.document import EditorDocument, SaveError, PageRangeError, merge_files, parse_ranges
from ..core.fonts import all_bundled, default_text_font
from ..core.geometry import to_unrotated
from ..core.overlays import ImageOverlay, TextOverlay
from .dialogs import ALIGN_NAMES, MergeDialog, TextEditDialog, TextInputDialog, color_button
from .page_view import PageView
from .printing import paint_document

APP = "PDF Atölyesi"
ZOOMS = [0.5, 0.75, 1.0, 1.25, 1.5, 2.0, 3.0, 4.0]


class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()
        self.ed: EditorDocument | None = None
        self.pending_image: tuple[bytes, str] | None = None
        self.text_style = {"fontsize": 12.0, "color": (0.0, 0.0, 0.0), "align": 0,
                           "fontpath": default_text_font().path}
        self.hl_color = (1.0, 0.9, 0.0)
        self.pen_color = (0.0, 0.2, 0.9)
        self.pen_width = 2.0
        self.search_hits: list[tuple[int, pymupdf.Rect]] = []
        self.search_index = -1
        self.setAcceptDrops(True)
        self.resize(1280, 860)
        self._build_ui()
        self._update_state()

    # ===================================================================== arayüz
    def _act(self, text, slot, shortcut=None, tip=None, checkable=False):
        a = QAction(text, self)
        a.triggered.connect(slot)
        if shortcut:
            a.setShortcuts(shortcut if isinstance(shortcut, list) else [shortcut])
        if tip:
            a.setToolTip(tip)
        a.setCheckable(checkable)
        return a

    def _build_ui(self):
        tb = QToolBar("Dosya")
        tb.setMovable(False)
        tb.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBar(tb)
        self.a_open = self._act("Dosya aç", self.open_dialog, QKeySequence.Open)
        self.a_save = self._act("Kaydet", self.save, QKeySequence.Save)
        self.a_saveas = self._act("Farklı kaydet", self.save_as, QKeySequence("Ctrl+Shift+S"))
        self.a_print = self._act("Yazdır", self.print_doc, QKeySequence.Print)
        self.a_preview = self._act("Baskı önizleme", self.print_preview)
        self.a_undo = self._act("Geri al", self.undo, [QKeySequence("Ctrl+Z")])
        self.a_redo = self._act("Yinele", self.redo, [QKeySequence("Ctrl+Y"), QKeySequence("Ctrl+Shift+Z")])
        self.a_merge = self._act("Birleştir", self.merge_dialog, tip="Birden çok PDF'yi sırayla birleştir")
        self.a_split = self._act("Sayfaları ayır", self.split_dialog, tip="Seçilen sayfalardan yeni PDF (ör. 1,3-5)")
        for a in (self.a_open, self.a_save, self.a_saveas, None, self.a_print, self.a_preview, None,
                  self.a_undo, self.a_redo, None, self.a_merge, self.a_split):
            tb.addSeparator() if a is None else tb.addAction(a)
        tb.addSeparator()
        self.a_rotl = self._act("⟲ Sola döndür", lambda: self.rotate_selected(-90))
        self.a_rotr = self._act("⟳ Sağa döndür", lambda: self.rotate_selected(90))
        self.a_del = self._act("Sayfayı sil", self.delete_selected_pages)
        for a in (self.a_rotl, self.a_rotr, self.a_del):
            tb.addAction(a)

        tb2 = QToolBar("Araçlar")
        tb2.setMovable(False)
        tb2.setToolButtonStyle(Qt.ToolButtonTextOnly)
        self.addToolBarBreak()
        self.addToolBar(tb2)
        self.tool_group = QActionGroup(self)
        self.tool_actions = {}
        for key, text in (("select", "Seç / Form doldur"), ("edit_text", "Metni düzenle"),
                          ("add_text", "Metin ekle"), ("image", "Kaşe / Görsel"),
                          ("highlight", "Vurgula"), ("pen", "Kalem")):
            a = self._act(text, lambda checked=False, k=key: self.set_tool(k), checkable=True)
            self.tool_group.addAction(a)
            tb2.addAction(a)
            self.tool_actions[key] = a
        self.tool_actions["select"].setChecked(True)
        tb2.addSeparator()
        self.a_zout = self._act("−", lambda: self.step_zoom(-1), QKeySequence.ZoomOut, "Uzaklaştır")
        self.a_zin = self._act("+", lambda: self.step_zoom(1), QKeySequence.ZoomIn, "Yakınlaştır")
        self.zoom_box = QComboBox()
        self.zoom_box.setEditable(True)
        self.zoom_box.addItems([f"%{int(z * 100)}" for z in ZOOMS])
        self.zoom_box.setCurrentText("%100")
        self.zoom_box.activated.connect(lambda *_: self._zoom_from_box())
        self.zoom_box.lineEdit().returnPressed.connect(self._zoom_from_box)
        self.a_fit = self._act("Genişliğe sığdır", self.fit_width, QKeySequence("Ctrl+0"))
        tb2.addAction(self.a_zout)
        tb2.addWidget(self.zoom_box)
        tb2.addAction(self.a_zin)
        tb2.addAction(self.a_fit)
        tb2.addSeparator()
        self.search = QLineEdit()
        self.search.setPlaceholderText("Metin ara…  (Enter: sonraki)")
        self.search.setClearButtonEnabled(True)
        self.search.setMaximumWidth(260)
        self.search.returnPressed.connect(self.find_next)
        self.search.textChanged.connect(lambda *_: self._reset_search())
        tb2.addWidget(self.search)
        self.search_info = QLabel("")
        tb2.addWidget(self.search_info)
        self.addAction(self._act("Ara", lambda: self.search.setFocus(), QKeySequence.Find))

        # sol: küçük resimler, orta: belge, sağ: araç ayarları
        self.thumbs = QListWidget()
        self.thumbs.setViewMode(QListWidget.ListMode)
        self.thumbs.setIconSize(QSize(120, 160))
        self.thumbs.setSpacing(4)
        self.thumbs.setDragDropMode(QAbstractItemView.InternalMove)
        self.thumbs.setDefaultDropAction(Qt.MoveAction)
        self.thumbs.setSelectionMode(QAbstractItemView.ExtendedSelection)
        self.thumbs.setStyleSheet("QListWidget{background:#dcdfe3;}")
        self.thumbs.setMinimumWidth(170)
        self.thumbs.setMaximumWidth(220)
        self.thumbs.currentRowChanged.connect(self._thumb_clicked)
        self.thumbs.model().rowsMoved.connect(lambda *_: QTimer.singleShot(0, self._thumbs_reordered))

        self.view = PageView()
        v = self.view
        v.editTextAt.connect(self.edit_text_at)
        v.addTextAt.connect(self.add_text_at)
        v.placeImageAt.connect(self.place_image_at)
        v.highlightRect.connect(lambda p, r: self._guard(self.ed.add_highlight, p,
                                                         pymupdf.Rect(r.x(), r.y(), r.right(), r.bottom()),
                                                         self.hl_color))
        v.inkStroke.connect(lambda p, pts: self._guard(self.ed.add_ink, p, pts, self.pen_color, self.pen_width))
        v.widgetClicked.connect(self.fill_widget)
        v.overlayMoved.connect(self.overlay_moved)
        v.overlayResized.connect(self.overlay_resized)
        v.overlaySelected.connect(self.overlay_selected)
        v.overlayDoubleClicked.connect(self.overlay_double_clicked)
        v.zoomRequested.connect(self.step_zoom)

        self.panel = QStackedWidget()
        self.panel.setMinimumWidth(220)
        self.panel.setMaximumWidth(270)
        self.panels = {}
        self._build_panels()

        self.empty = QLabel("PDF dosyasını buraya sürükleyip bırakın\nveya “Dosya aç” düğmesine tıklayın.")
        self.empty.setAlignment(Qt.AlignCenter)
        self.empty.setStyleSheet("font-size:18px; color:#666;")
        self.center = QStackedWidget()
        self.center.addWidget(self.empty)
        self.center.addWidget(self.view)

        split = QSplitter()
        split.addWidget(self.thumbs)
        split.addWidget(self.center)
        split.addWidget(self.panel)
        split.setStretchFactor(0, 0)
        split.setStretchFactor(1, 1)
        split.setStretchFactor(2, 0)
        split.setChildrenCollapsible(False)
        split.setSizes([180, 2000, 250])
        self.split = split
        self.setCentralWidget(split)
        self.status = self.statusBar()
        self.page_label = QLabel()
        self.page_label.setMinimumWidth(170)
        self.status.addPermanentWidget(self.page_label)

    def _panel(self, key, title):
        w = QWidget()
        lay = QVBoxLayout(w)
        lab = QLabel(f"<b>{title}</b>")
        lay.addWidget(lab)
        self.panel.addWidget(w)
        self.panels[key] = w
        return lay

    def _hint(self, lay, text):
        l = QLabel(text)
        l.setWordWrap(True)
        l.setStyleSheet("color:#555;")
        lay.addWidget(l)

    def _build_panels(self):
        lay = self._panel("select", "Seç / Form doldur")
        self._hint(lay, "• Form alanına tıklayarak yazı girin; onay kutusuna tıklayarak işaretleyin.\n"
                        "• Eklediğiniz yazı ve kaşeleri sürükleyerek taşıyın, Delete ile silin.\n"
                        "• Sayfaları soldaki küçük resimlerden sürükleyerek sıralayın.")
        lay.addStretch()

        lay = self._panel("edit_text", "Metni düzenle")
        self._hint(lay, "Sayfadaki tüm yazılar kesik çizgili kutu olarak görünür. Bir kutuya tıklayın ve "
                        "doğrudan sayfada yazın; üstteki çubuktan yazı tipi, punto, kalın, italik, renk ve "
                        "hizalamayı değiştirin.\n\n• Enter: yeni satır\n• Ctrl+Enter, “Tamam” ya da kutunun "
                        "dışına tıklama: kaydet\n• Esc: vazgeç\n• Ctrl+Z: son düzenlemeyi geri al\n\n"
                        "Paragraflar satır satır yeniden akar; alttaki yazıyla çakışırsa uyarı çıkar.")
        lay.addStretch()

        lay = self._panel("add_text", "Metin ekle")
        self._hint(lay, "Sayfada yazmak istediğiniz yere tıklayın. Seçili yazının ayarları aşağıdan değiştirilir.")
        self.t_text = QPlainTextEdit()
        self.t_text.setPlaceholderText("Seçili yazının metni")
        self.t_text.setMaximumHeight(80)
        lay.addWidget(self.t_text)
        self.t_apply = QPushButton("Metni güncelle")
        self.t_apply.clicked.connect(self._apply_text_from_panel)
        lay.addWidget(self.t_apply)
        lay.addWidget(QLabel("Punto:"))
        self.t_size = QDoubleSpinBox()
        self.t_size.setRange(4, 144)
        self.t_size.setValue(12)
        self.t_size.setSuffix(" pt")
        self.t_size.editingFinished.connect(lambda: self._style_changed(fontsize=self.t_size.value()))
        lay.addWidget(self.t_size)
        lay.addWidget(QLabel("Renk:"))
        self.t_color = color_button(self.text_style["color"], lambda c: self._style_changed(color=c))
        lay.addWidget(self.t_color)
        lay.addWidget(QLabel("Hizalama:"))
        self.t_align = QComboBox()
        self.t_align.addItems(ALIGN_NAMES)
        self.t_align.activated.connect(lambda i: self._style_changed(align=i))
        lay.addWidget(self.t_align)
        lay.addWidget(QLabel("Yazı tipi:"))
        self.t_font = QComboBox()
        self._fonts = all_bundled()
        for f in self._fonts:
            self.t_font.addItem(f.label.replace(" (programla gelen)", ""), f.path)
        win_arial = Path(os.environ.get("WINDIR", "C:/Windows")) / "Fonts" / "arial.ttf"
        from ..core.fonts import roundtrips
        if win_arial.exists() and roundtrips(str(win_arial)):
            self.t_font.insertItem(0, "Arial", str(win_arial))
        self.t_font.setCurrentIndex(max(0, self.t_font.findData(self.text_style["fontpath"])))
        self.t_font.activated.connect(lambda i: self._style_changed(fontpath=self.t_font.itemData(i)))
        lay.addWidget(self.t_font)
        lay.addStretch()

        lay = self._panel("image", "Kaşe / Görsel")
        self._hint(lay, "Görsel seçin, sonra sayfada koymak istediğiniz yere tıklayın. "
                        "Seçili görseli sağ alt köşesinden sürükleyerek oranı korunarak boyutlandırın.")
        b = QPushButton("Görsel seç (PNG/JPG)…")
        b.clicked.connect(self.choose_image)
        lay.addWidget(b)
        self.img_label = QLabel("Seçili görsel: yok")
        self.img_label.setWordWrap(True)
        self.img_label.setMinimumHeight(40)
        lay.addWidget(self.img_label)
        self.keep_stamp = QCheckBox("Bu görseli kaşelerime kaydet")
        lay.addWidget(self.keep_stamp)
        lay.addWidget(QLabel("Kayıtlı kaşelerim:"))
        self.stamp_list = QListWidget()
        self.stamp_list.setIconSize(QSize(90, 50))
        self.stamp_list.itemClicked.connect(self._stamp_chosen)
        lay.addWidget(self.stamp_list)
        b2 = QPushButton("Seçili kaşeyi listeden sil")
        b2.clicked.connect(self._delete_stamp)
        lay.addWidget(b2)
        lay.addWidget(QLabel("Seçili görselin genişliği:"))
        self.img_w = QDoubleSpinBox()
        self.img_w.setRange(5, 2000)
        self.img_w.setSuffix(" pt")
        self.img_w.setValue(120)
        self.img_w.editingFinished.connect(self._img_width_changed)
        lay.addWidget(self.img_w)
        self._reload_stamps()

        lay = self._panel("highlight", "Vurgula")
        self._hint(lay, "Vurgulamak istediğiniz yazının üzerinde fareyle bir dikdörtgen çizin.")
        lay.addWidget(QLabel("Renk:"))
        lay.addWidget(color_button(self.hl_color, lambda c: setattr(self, "hl_color", c)))
        lay.addStretch()

        lay = self._panel("pen", "Kalem")
        self._hint(lay, "Fareyi basılı tutarak serbestçe çizin.")
        lay.addWidget(QLabel("Renk:"))
        lay.addWidget(color_button(self.pen_color, lambda c: setattr(self, "pen_color", c)))
        lay.addWidget(QLabel("Kalınlık:"))
        pw = QDoubleSpinBox()
        pw.setRange(0.5, 20)
        pw.setValue(self.pen_width)
        pw.setSuffix(" pt")
        pw.valueChanged.connect(lambda v: setattr(self, "pen_width", v))
        lay.addWidget(pw)
        lay.addStretch()

    # ===================================================================== durum
    def _update_state(self):
        has = self.ed is not None
        for a in (self.a_save, self.a_saveas, self.a_print, self.a_preview, self.a_split,
                  self.a_rotl, self.a_rotr, self.a_del, self.a_fit, self.a_zin, self.a_zout):
            a.setEnabled(has)
        self.a_undo.setEnabled(has and self.ed.can_undo())
        self.a_redo.setEnabled(has and self.ed.can_redo())
        self.a_undo.setToolTip(f"Geri al: {self.ed.undo_label()}" if has and self.ed.can_undo() else "Geri al (Ctrl+Z)")
        self.center.setCurrentIndex(1 if has else 0)
        name = Path(self.ed.save_path or self.ed.source_path or "Adsız").name if has else ""
        star = "*" if has and self.ed.dirty else ""
        self.setWindowTitle(f"{star}{name} — {APP}" if has else APP)
        if has:
            self.page_label.setText(f"Sayfa {self.view.page_no + 1} / {self.ed.page_count}   "
                                    f"%{round(self.view.zoom * 100)}")

    def _doc_changed(self):
        if not self.ed:
            return
        self.view.refresh()
        self._rebuild_thumbs()
        self._update_state()
        oid = self.view.selected_overlay_id()
        if oid is not None and self.ed.find_overlay(oid)[1] is not None:
            self.overlay_selected(oid, switch_tool=False)

    def _guard(self, fn, *args, **kw):
        try:
            return fn(*args, **kw)
        except (ValueError, RuntimeError, textedit.TextEditError) as e:
            QMessageBox.warning(self, APP, str(e))

    # ===================================================================== dosya
    def open_dialog(self):
        files, _ = QFileDialog.getOpenFileNames(self, "PDF aç", "", "PDF dosyaları (*.pdf)")
        if len(files) > 1:
            self.merge_dialog(files)
        elif files:
            self.open_file(files[0])

    def maybe_save(self) -> bool:
        """Kaydedilmemiş değişiklik varsa sorar. Devam edilebilirse True."""
        if not self.ed or not self.ed.dirty:
            return True
        box = QMessageBox(self)
        box.setIcon(QMessageBox.Warning)
        box.setWindowTitle(APP)
        box.setText("Kaydedilmemiş değişiklikler var. Ne yapmak istersiniz?")
        b_save = box.addButton("Kaydet", QMessageBox.AcceptRole)
        b_discard = box.addButton("Kaydetmeden çık", QMessageBox.DestructiveRole)
        b_cancel = box.addButton("Vazgeç", QMessageBox.RejectRole)
        box.setDefaultButton(b_save)
        box.exec()
        c = box.clickedButton()
        if c is b_save:
            return self.save()
        return c is b_discard

    def open_file(self, path: str) -> bool:
        if not self.maybe_save():
            return False
        try:
            try:
                ed = EditorDocument.open(path)
            except PermissionError:
                pw, ok = QInputDialog.getText(self, APP, f"“{Path(path).name}” şifreli. Şifreyi girin:",
                                              QLineEdit.Password)
                if not ok:
                    return False
                ed = EditorDocument.open(path, pw)
        except PermissionError:
            QMessageBox.warning(self, APP, "Şifre yanlış; dosya açılamadı.")
            return False
        except Exception as e:
            QMessageBox.warning(self, APP, f"Dosya açılamadı:\n{path}\n\n{e}")
            return False
        self._set_doc(ed)
        return True

    def _set_doc(self, ed):
        self.ed = ed
        ed.listeners.append(self._doc_changed)
        self.view.set_document(ed, 0)
        self._reset_search()
        self._rebuild_thumbs()
        self._update_state()
        QTimer.singleShot(0, self.fit_width)

    def save(self) -> bool:
        if not self.ed:
            return False
        self.view.end_session(commit=True)
        if not self.ed.save_path:
            return self.save_as()
        return self._save_to(self.ed.save_path)

    def save_as(self) -> bool:
        if not self.ed:
            return False
        path, _ = QFileDialog.getSaveFileName(self, "Farklı kaydet", self.ed.suggested_name(),
                                              "PDF dosyaları (*.pdf)",
                                              options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return False
        if not path.lower().endswith(".pdf"):
            path += ".pdf"
        if os.path.exists(path):
            r = QMessageBox.question(self, APP, f"“{Path(path).name}” zaten var.\nÜzerine yazılsın mı?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.No)
            if r != QMessageBox.Yes:
                return False
        return self._save_to(path)

    def _save_to(self, path) -> bool:
        try:
            self.ed.save(path)
        except SaveError as e:
            r = QMessageBox.critical(self, APP, f"Kayıt başarısız oldu:\n{e}\n\nDüzenlemeleriniz ekranda duruyor. "
                                     "Başka bir konuma kaydetmek ister misiniz?",
                                     QMessageBox.Yes | QMessageBox.No, QMessageBox.Yes)
            if r == QMessageBox.Yes:
                self.ed.save_path = None
                return self.save_as()
            return False
        except Exception as e:
            QMessageBox.critical(self, APP, f"Kayıt başarısız oldu:\n{e}\n\nDüzenlemeleriniz ekranda duruyor.")
            return False
        self.status.showMessage(f"Kaydedildi: {path}", 6000)
        self._update_state()
        return True

    def closeEvent(self, e):
        self.view.end_session(commit=True)
        if self.maybe_save():
            e.accept()
        else:
            e.ignore()

    def dragEnterEvent(self, e):
        if e.mimeData().hasUrls():
            e.acceptProposedAction()

    def dropEvent(self, e):
        files = [u.toLocalFile() for u in e.mimeData().urls() if u.toLocalFile().lower().endswith(".pdf")]
        imgs = [u.toLocalFile() for u in e.mimeData().urls()
                if u.toLocalFile().lower().endswith((".png", ".jpg", ".jpeg"))]
        if len(files) > 1:
            self.merge_dialog(files)
        elif files:
            self.open_file(files[0])
        elif imgs and self.ed:
            self._load_pending_image(imgs[0])
            self.set_tool("image")

    # ===================================================================== birleştir / ayır
    def merge_dialog(self, files=None):
        dlg = MergeDialog(files or [], self)
        if not files:
            dlg._add()
        if dlg.exec() != MergeDialog.Accepted:
            return
        paths = dlg.paths()
        if len(paths) < 1:
            return
        if not self.maybe_save():
            return
        try:
            data = merge_files(paths)
        except PermissionError:
            QMessageBox.warning(self, APP, "Şifreli bir dosya birleştirilemedi. Önce şifresini kaldırın.")
            return
        except Exception as e:
            QMessageBox.warning(self, APP, f"Birleştirme başarısız:\n{e}")
            return
        first = Path(paths[0])
        ed = EditorDocument.from_bytes(data, str(first.with_name(first.stem + "_birlesik.pdf")))
        ed.dirty = True
        self._set_doc(ed)

    def split_dialog(self):
        if not self.ed:
            return
        sel = sorted(i.row() for i in self.thumbs.selectedIndexes())
        default = ",".join(str(i + 1) for i in sel) if len(sel) > 1 else f"1-{self.ed.page_count}"
        spec, ok = QInputDialog.getText(self, "Sayfaları ayır",
                                        f"Yeni PDF'ye alınacak sayfalar (belge {self.ed.page_count} sayfa).\n"
                                        "Örnek: 1,3-5", text=default)
        if not ok:
            return
        try:
            idx = parse_ranges(spec, self.ed.page_count)
        except PageRangeError as e:
            QMessageBox.warning(self, APP, str(e))
            return
        base = Path(self.ed.suggested_name())
        path, _ = QFileDialog.getSaveFileName(self, "Ayrılan sayfaları kaydet",
                                              str(base.with_name(base.stem.replace("_duzenlendi", "") + "_secilen.pdf")),
                                              "PDF dosyaları (*.pdf)", options=QFileDialog.DontConfirmOverwrite)
        if not path:
            return
        if os.path.exists(path) and QMessageBox.question(self, APP, "Dosya var, üzerine yazılsın mı?") != QMessageBox.Yes:
            return
        try:
            self.ed.export_pages(spec, path)
            self.status.showMessage(f"{len(idx)} sayfa kaydedildi: {path}", 6000)
        except SaveError as e:
            QMessageBox.critical(self, APP, f"Kayıt başarısız: {e}")

    # ===================================================================== sayfalar
    def _rebuild_thumbs(self):
        t = self.thumbs
        self._thumbs_busy = True
        t.blockSignals(True)
        cur = self.view.page_no
        t.clear()
        if self.ed:
            for i in range(self.ed.page_count):
                pg = self.ed.doc[i]
                z = 150 / max(pg.rect.width, pg.rect.height)
                pm = pg.get_pixmap(matrix=pymupdf.Matrix(z, z), annots=True)
                img = QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format_RGB888).copy()
                it = QListWidgetItem(QIcon(QPixmap.fromImage(img)), str(i + 1))
                it.setData(Qt.UserRole, i)
                it.setTextAlignment(Qt.AlignHCenter)
                t.addItem(it)
            t.setCurrentRow(cur)
        t.blockSignals(False)
        self._thumbs_busy = False

    def _thumb_clicked(self, row):
        if self.ed and row >= 0 and row != self.view.page_no:
            self.go_page(row)

    def _thumbs_reordered(self):
        if getattr(self, "_thumbs_busy", False) or not self.ed:
            return
        order = [self.thumbs.item(i).data(Qt.UserRole) for i in range(self.thumbs.count())]
        if order != list(range(len(order))):
            cur = self.view.page_no
            self.view.page_no = order.index(cur) if cur in order else 0
            self.ed.reorder(order)

    def selected_pages(self):
        sel = sorted({i.row() for i in self.thumbs.selectedIndexes()})
        return sel or [self.view.page_no]

    def rotate_selected(self, delta):
        if self.ed:
            sel = self.selected_pages()
            self.ed.rotate_pages(sel, delta)
            self._reselect(sel)

    def _reselect(self, rows):
        for r in rows:
            if 0 <= r < self.thumbs.count():
                self.thumbs.item(r).setSelected(True)

    def delete_selected_pages(self):
        if not self.ed:
            return
        sel = self.selected_pages()
        r = QMessageBox.question(self, APP, f"{len(sel)} sayfa silinsin mi? (Ctrl+Z ile geri alabilirsiniz)")
        if r == QMessageBox.Yes:
            self._guard(self.ed.delete_pages, sel)

    def go_page(self, n):
        if not self.ed:
            return
        n = max(0, min(n, self.ed.page_count - 1))
        if n != self.view.page_no:
            self.view.end_session(commit=True)
        self.view.page_no = n
        self.view.refresh()
        self.thumbs.blockSignals(True)
        self.thumbs.setCurrentRow(n)
        self.thumbs.blockSignals(False)
        self._update_state()

    # ===================================================================== yakınlaştırma
    def set_zoom(self, z):
        self.view.end_session(commit=True)
        z = max(0.2, min(6.0, z))
        self.view.zoom = z
        self.zoom_box.setCurrentText(f"%{round(z * 100)}")
        self.view.refresh()
        self._update_state()

    def step_zoom(self, d):
        z = self.view.zoom
        if d > 0:
            nxt = [x for x in ZOOMS if x > z + 0.01]
            self.set_zoom(nxt[0] if nxt else z * 1.25)
        else:
            prv = [x for x in ZOOMS if x < z - 0.01]
            self.set_zoom(prv[-1] if prv else z / 1.25)

    def _zoom_from_box(self):
        t = self.zoom_box.currentText().replace("%", "").strip()
        try:
            self.set_zoom(float(t) / 100)
        except ValueError:
            pass

    def fit_width(self):
        if self.ed:
            w = self.view.viewport().width() - 60
            self.set_zoom(w / self.ed.doc[self.view.page_no].rect.width)

    # ===================================================================== arama
    def _reset_search(self):
        self.search_hits, self.search_index = [], -1
        self.search_info.setText("")
        if self.ed:
            self.view.set_search_rects([])

    def find_next(self):
        if not self.ed or not self.search.text().strip():
            return
        if not self.search_hits:
            q = self.search.text()
            for i in range(self.ed.page_count):
                for r in self.ed.doc[i].search_for(q):
                    self.search_hits.append((i, r))
            if not self.search_hits:
                self.search_info.setText(" Bulunamadı")
                return
        self.search_index = (self.search_index + 1) % len(self.search_hits)
        p, r = self.search_hits[self.search_index]
        self.view.page_no = p
        self.view._search_rects = [h[1] for h in self.search_hits if h[0] == p]
        self.go_page(p)
        self.search_info.setText(f" {self.search_index + 1}/{len(self.search_hits)}")

    # ===================================================================== araçlar
    def set_tool(self, key):
        if key != "edit_text":
            self.view.end_session(commit=True)
        self.tool_actions[key].setChecked(True)
        self.view.set_tool(key)
        self.panel.setCurrentWidget(self.panels[key])

    def edit_text_at(self, page_no, pt: QPointF):
        try:
            target = self.ed.find_text(page_no, (pt.x(), pt.y()))
        except textedit.TextEditError as e:
            QMessageBox.information(self, "Metni düzenle", str(e))
            return
        dlg = TextEditDialog(self.ed, target, self)
        if dlg.exec() == TextEditDialog.Accepted and dlg.plan:
            try:
                self.ed.apply_text_edit(dlg.plan)
                self.status.showMessage(f"“{target.text}” → “{dlg.plan.new_text}”", 6000)
            except textedit.TextEditError as e:
                QMessageBox.warning(self, "Metni düzenle", str(e))

    def add_text_at(self, page_no, pt: QPointF):
        dlg = TextInputDialog("Metin ekle", "", self)
        if dlg.exec() != TextInputDialog.Accepted or not dlg.text().strip():
            return
        ov = self.ed.add_text(page_no, (pt.x(), pt.y()), dlg.text(), **self.text_style)
        self.view.select_overlay(ov.id)
        self.overlay_selected(ov.id)

    def _style_changed(self, **kw):
        self.text_style.update(kw)
        oid = self.view.selected_overlay_id()
        if oid is not None:
            _, o = self.ed.find_overlay(oid)
            if isinstance(o, TextOverlay) and any(getattr(o, k) != v for k, v in kw.items()):
                self.ed.update_overlay(oid, "Yazı biçimi", **kw)

    def _apply_text_from_panel(self):
        oid = self.view.selected_overlay_id()
        _, o = self.ed.find_overlay(oid) if (self.ed and oid is not None) else (None, None)
        if isinstance(o, TextOverlay) and self.t_text.toPlainText().strip():
            self.ed.update_overlay(oid, "Yazıyı değiştir", text=self.t_text.toPlainText())

    def overlay_selected(self, oid, switch_tool=True):
        if oid is None or not self.ed:
            return
        _, o = self.ed.find_overlay(oid)
        if isinstance(o, TextOverlay):
            if switch_tool and self.view.tool not in ("add_text",):
                self.set_tool("add_text")
            self.t_text.setPlainText(o.text)
            self.t_size.setValue(o.fontsize)
            self.t_color.set_color(o.color)
            self.t_align.setCurrentIndex(o.align)
            i = self.t_font.findData(o.fontpath)
            if i >= 0:
                self.t_font.setCurrentIndex(i)
        elif isinstance(o, ImageOverlay):
            if switch_tool and self.view.tool not in ("image",):
                self.set_tool("image")
            self.img_w.setValue(o.w)

    def overlay_double_clicked(self, oid):
        _, o = self.ed.find_overlay(oid)
        if isinstance(o, TextOverlay):
            dlg = TextInputDialog("Yazıyı düzenle", o.text, self)
            if dlg.exec() == TextInputDialog.Accepted and dlg.text().strip():
                self.ed.update_overlay(oid, "Yazıyı değiştir", text=dlg.text())

    def overlay_moved(self, oid, center: QPointF):
        p, o = self.ed.find_overlay(oid)
        if o is None:
            return
        c = to_unrotated(self.ed.doc[p], (center.x(), center.y()))
        self.ed.update_overlay(oid, "Taşı", cx=c.x, cy=c.y)

    def overlay_resized(self, oid, center: QPointF, w, h):
        p, o = self.ed.find_overlay(oid)
        if o is None:
            return
        c = to_unrotated(self.ed.doc[p], (center.x(), center.y()))
        self.ed.update_overlay(oid, "Boyutlandır", cx=c.x, cy=c.y, w=w, h=h)
        self.img_w.setValue(w)

    def _img_width_changed(self):
        oid = self.view.selected_overlay_id()
        if oid is None:
            return
        _, o = self.ed.find_overlay(oid)
        if isinstance(o, ImageOverlay) and abs(o.w - self.img_w.value()) > 0.01:
            w = self.img_w.value()
            self.ed.update_overlay(oid, "Boyutlandır", w=w, h=w * o.h / o.w)

    # ----- görseller / kaşeler
    def choose_image(self):
        f, _ = QFileDialog.getOpenFileName(self, "Görsel seç", "", "Görseller (*.png *.jpg *.jpeg)")
        if f:
            self._load_pending_image(f)

    def _load_pending_image(self, path):
        try:
            data = Path(path).read_bytes()
            pymupdf.Pixmap(data)
        except Exception as e:
            QMessageBox.warning(self, APP, f"Görsel açılamadı: {e}")
            return
        self.pending_image = (data, Path(path).name)
        self.img_label.setText(f"Seçili görsel: {Path(path).name}\nSayfada yerleştirmek için tıklayın.")
        if self.keep_stamp.isChecked():
            stamps.save_stamp(data, Path(path).name)
            self._reload_stamps()

    def _reload_stamps(self):
        self.stamp_list.clear()
        try:
            for p in stamps.list_stamps():
                it = QListWidgetItem(QIcon(str(p)), p.stem)
                it.setData(Qt.UserRole, str(p))
                self.stamp_list.addItem(it)
        except OSError:
            pass

    def _stamp_chosen(self, it):
        p = it.data(Qt.UserRole)
        self.pending_image = (Path(p).read_bytes(), Path(p).name)
        self.img_label.setText(f"Seçili kaşe: {Path(p).stem}\nSayfada yerleştirmek için tıklayın.")

    def _delete_stamp(self):
        it = self.stamp_list.currentItem()
        if it and QMessageBox.question(self, APP, f"“{it.text()}” kaşe listesinden silinsin mi?") == QMessageBox.Yes:
            stamps.delete_stamp(Path(it.data(Qt.UserRole)))
            self._reload_stamps()

    def place_image_at(self, page_no, pt: QPointF):
        if not self.pending_image:
            self.choose_image()
            if not self.pending_image:
                return
        data, name = self.pending_image
        if self.keep_stamp.isChecked():
            stamps.save_stamp(data, name)
            self._reload_stamps()
        ov = self.ed.add_image(page_no, (pt.x(), pt.y()), data, self.img_w.value(), name)
        self.view.select_overlay(ov.id)

    # ----- formlar
    def fill_widget(self, page_no, pt: QPointF):
        w = self.ed.widget_at(page_no, (pt.x(), pt.y()))
        if w is None:
            return
        if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
            on = w.field_value not in (False, "Off", "", None)
            self.ed.set_field(page_no, w.field_name, not on)
        elif w.field_type in (pymupdf.PDF_WIDGET_TYPE_TEXT,):
            val, ok = QInputDialog.getText(self, "Form alanı", f"{w.field_label or w.field_name}:",
                                           text=str(w.field_value or ""))
            if ok:
                self.ed.set_field(page_no, w.field_name, val)
        elif w.field_type in (pymupdf.PDF_WIDGET_TYPE_COMBOBOX, pymupdf.PDF_WIDGET_TYPE_LISTBOX):
            items = [c if isinstance(c, str) else c[1] for c in (w.choice_values or [])]
            if items:
                val, ok = QInputDialog.getItem(self, "Form alanı", w.field_name, items, editable=False)
                if ok:
                    self.ed.set_field(page_no, w.field_name, val)

    # ===================================================================== geri al
    def undo(self):
        if self.view.session is not None and self.view.session.active:
            self.view.session.item.document().undo()
            return
        if self.ed and self.ed.undo():
            self.status.showMessage("Geri alındı", 2000)

    def redo(self):
        if self.view.session is not None and self.view.session.active:
            self.view.session.item.document().redo()
            return
        if self.ed and self.ed.redo():
            self.status.showMessage("Yinelendi", 2000)

    # ===================================================================== yazdır
    def _printer(self):
        p = QPrinter(QPrinter.HighResolution)
        p.setDocName(Path(self.ed.suggested_name()).stem)
        return p

    def print_doc(self):
        if not self.ed:
            return
        printer = self._printer()
        dlg = QPrintDialog(printer, self)
        dlg.setWindowTitle("Yazdır")
        if dlg.exec() == QPrintDialog.Accepted:
            self._do_print(printer)

    def print_preview(self):
        if not self.ed:
            return
        printer = self._printer()
        dlg = QPrintPreviewDialog(printer, self)
        dlg.setWindowTitle("Baskı önizleme")
        dlg.paintRequested.connect(self._do_print)
        dlg.resize(1000, 800)
        dlg.exec()

    def _do_print(self, printer):
        flat = self.ed.flattened()
        pages = None
        if printer.printRange() == QPrinter.PageRange and printer.fromPage() > 0:
            pages = list(range(printer.fromPage() - 1, min(printer.toPage(), flat.page_count)))
        try:
            paint_document(printer, flat, pages)
        except Exception as e:
            QMessageBox.warning(self, APP, f"Yazdırma başarısız: {e}")
