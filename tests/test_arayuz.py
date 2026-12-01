"""Arayüz testleri (ekransız Qt). Fare/klavye olayları gerçek widget'lara gönderilir."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PIL import Image  # noqa: E402
from PySide6.QtCore import QPoint, QPointF, Qt  # noqa: E402
from PySide6.QtPrintSupport import QPrinter  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication, QFileDialog, QInputDialog, QMessageBox  # noqa: E402

from pdf_atolyesi.ui import dialogs, main_window  # noqa: E402
from pdf_atolyesi.ui.main_window import MainWindow  # noqa: E402
from pdf_atolyesi.ui.page_view import OverlayItem  # noqa: E402
from pdf_atolyesi.ui.printing import paint_document  # noqa: E402
from tests.fixtures import build_all  # noqa: E402
from tests.test_kabul import _color_bbox, poppler_render  # noqa: E402

SHOTS = Path(os.environ.get("PDFA_SHOTS", "/tmp/pdfa_shots"))


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    os.environ["APPDATA"] = str(SHOTS / "appdata")
    yield a


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return build_all(tmp_path_factory.mktemp("ui_ornek"))


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1280, 860)
    w.show()
    QTest.qWaitForWindowExposed(w)
    yield w
    if w.ed:
        w.ed.dirty = False
    w.close()


def scene_to_view(w, x, y):
    return w.view.mapFromScene(QPointF(x, y))


def shot(w, name):
    SHOTS.mkdir(parents=True, exist_ok=True)
    w.grab().save(str(SHOTS / name))


def test_ui_metni_duzenle(win, files, tmp_path, monkeypatch):
    assert win.open_file(str(files["offer"]))
    win.set_zoom(1.0)
    win.set_tool("edit_text")
    hit = win.ed.doc[0].search_for("1.250 EUR")[0]
    pos = scene_to_view(win, hit.x0 + 10, hit.y0 + 5)
    captured = {}

    def fake_exec(self):
        self.new.setText("1.450 EUR")
        self.update_preview()
        captured["warn"] = self.warn.text()
        captured["font"] = self.font.currentText()
        self.grab().save(str(SHOTS / "metin_duzenle_diyalog.png"))
        return dialogs.TextEditDialog.Accepted

    monkeypatch.setattr(dialogs.TextEditDialog, "exec", fake_exec)
    QTest.mouseDClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, pos)
    assert "sığıyor" in captured["warn"], captured
    assert len(win.ed.doc[0].search_for("1.450 EUR")) == 1
    shot(win, "metin_duzenle_sonra.png")
    # Ctrl+Z geri alır, Ctrl+Y yineler
    QTest.keyClick(win.view, Qt.Key_Z, Qt.ControlModifier)
    assert len(win.ed.doc[0].search_for("1.250 EUR")) == 1
    QTest.keyClick(win.view, Qt.Key_Y, Qt.ControlModifier)
    assert len(win.ed.doc[0].search_for("1.450 EUR")) == 1
    # Kaydet: ilk kayıtta önerilen ad
    seen = {}

    def fake_save(parent, title, suggested, flt, options=None):
        seen["name"] = suggested
        return str(tmp_path / "teklif_duzenlendi.pdf"), flt
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(fake_save))
    assert win.save()
    assert seen["name"].endswith("teklif_duzenlendi.pdf")
    assert not win.ed.dirty


def test_ui_tasinmayan_metin_aciklama(win, files, monkeypatch):
    win.open_file(str(files["cmr"]))
    win.set_tool("edit_text")
    msgs = []
    monkeypatch.setattr(QMessageBox, "information", staticmethod(lambda *a, **k: msgs.append(a[2])))
    QTest.mouseDClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 100, 100))
    assert msgs and "taranmış" in msgs[0]
    assert not win.ed.can_undo()


def test_ui_cmr_kase_yazdirma(win, files, tmp_path, monkeypatch):
    win.open_file(str(files["cmr"]))
    win.set_zoom(1.5)
    z = 1.5
    # metin ekle (%150)
    win.set_tool("add_text")
    win.text_style.update(fontsize=18, color=(0, 0, 0.85))
    monkeypatch.setattr(dialogs.TextInputDialog, "exec", lambda self: dialogs.TextInputDialog.Accepted)
    monkeypatch.setattr(dialogs.TextInputDialog, "text", lambda self: "34 ABC 123")
    monkeypatch.setattr(main_window.TextInputDialog, "exec", lambda self: dialogs.TextInputDialog.Accepted)
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 300 * z, 120 * z))
    assert win.ed.overlays[0][0].text == "34 ABC 123"
    # kaşe: önce başka yere koy, sonra sürükleyerek hedefe taşı
    win.set_tool("image")
    win.keep_stamp.setChecked(True)
    win._load_pending_image(str(files["stamp"]))
    win.img_w.setValue(150)
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 400 * z, 300 * z))
    assert len(win.ed.overlays[0]) == 2
    assert win.stamp_list.count() >= 1            # kaşe cihazda saklandı
    item = [i for i in win.view.scene().items() if isinstance(i, OverlayItem) and getattr(i.ov, "name", "")][0]
    start = scene_to_view(win, 400 * z, 300 * z)
    end = scene_to_view(win, 600 * z, 400 * z)
    vp = win.view.viewport()
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, start)
    for k in range(1, 11):
        QTest.mouseMove(vp, start + (end - start) * k / 10)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, end)
    st = [o for o in win.ed.overlays[0] if hasattr(o, "data")][0]
    page = win.ed.doc[0]
    from pdf_atolyesi.core.geometry import to_display
    c = to_display(page, (st.cx, st.cy))
    assert abs(c.x - 600) < 2 and abs(c.y - 400) < 2, c
    # köşeden boyutlandır (oran korunur)
    ratio = st.h / st.w
    item = [i for i in win.view.scene().items() if isinstance(i, OverlayItem) and getattr(i.ov, "name", "")][0]
    assert item.isSelected()
    corner = item.mapToScene(item._handle().center())
    h0 = win.view.mapFromScene(corner)
    h1 = h0 + QPoint(60, 0)
    QTest.mousePress(vp, Qt.LeftButton, Qt.NoModifier, h0)
    for k in range(1, 7):
        QTest.mouseMove(vp, h0 + (h1 - h0) * k / 6)
    QTest.mouseRelease(vp, Qt.LeftButton, Qt.NoModifier, h1)
    st2 = [o for o in win.ed.overlays[0] if hasattr(o, "data")][0]
    assert st2.w > st.w + 30 and abs(st2.h / st2.w - ratio) < 0.01
    win.ed.undo()                                  # boyutlandırmayı geri al
    shot(win, "cmr_kase.png")

    out = tmp_path / "cmr_duzenlendi.pdf"
    win.ed.save(str(out))
    # Yazdırma: aynı çizim yolu PDF yazıcıya
    printer = QPrinter(QPrinter.HighResolution)
    printer.setOutputFormat(QPrinter.PdfFormat)
    pr = tmp_path / "baski.pdf"
    printer.setOutputFileName(str(pr))
    paint_document(printer, win.ed.flattened(), dpi=150)
    pd = pymupdf.open(str(pr))
    pp = pd[0]
    assert pp.rect.width > pp.rect.height      # yatay sayfa yatay basılıyor
    pm = pp.get_pixmap(dpi=72)
    img = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
    img.save(SHOTS / "baski_onizleme.png")
    # baskıda sayfa kâğıda oranla ölçeklenir: göreli konumu karşılaştır
    sx, sy = img.width / page.rect.width, img.height / page.rect.height
    s = min(sx, sy)
    ox = (img.width - page.rect.width * s) / 2
    oy = (img.height - page.rect.height * s) / 2
    red = _color_bbox(img, lambda p: p[0] > 170 and p[1] < 100 and p[2] < 100)
    cx, cy = ((red[0] + red[2]) / 2 - ox) / s, ((red[1] + red[3]) / 2 - oy) / s
    assert abs(cx - 600) < 8 and abs(cy - 400) < 8, (cx, cy)
    blue = _color_bbox(img, lambda p: p[2] > 140 and p[0] < 90 and p[1] < 90)
    bx, by = (blue[0] - ox) / s, (blue[1] - oy) / s
    assert abs(bx - 302) < 8 and abs(by - 124) < 10, (bx, by)


def test_ui_form(win, files, tmp_path, monkeypatch):
    win.open_file(str(files["form"]))
    win.set_zoom(1.0)
    win.set_tool("select")
    monkeypatch.setattr(QInputDialog, "getText", staticmethod(lambda *a, **k: ("Iğdır, Şişli, Çeşme", True)))
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 100, 60))
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 57, 97))
    shot(win, "form.png")
    out = tmp_path / "f.pdf"
    win.ed.save(str(out))
    vals = {w.field_name: w.field_value for w in pymupdf.open(str(out))[0].widgets()}
    assert vals["adres"] == "Iğdır, Şişli, Çeşme"
    assert vals["teslim_alindi"] not in ("Off", False, "")


def test_ui_sayfa_surukle_sil_geri_al(win, files, tmp_path):
    from pdf_atolyesi.core.document import merge_files, EditorDocument
    ed = EditorDocument.from_bytes(merge_files([str(files["A"]), str(files["B"])]), "birlesik.pdf")
    win._set_doc(ed)
    labels = lambda: [p.get_text().split("ETIKET:")[1].split()[0] for p in win.ed.doc]  # noqa
    # küçük resim listesinde B2'yi başa taşı (sürükle-bırak ile aynı model işlemi)
    m = win.thumbs.model()
    m.moveRow(m.index(0, 0).parent(), 3, m.index(0, 0).parent(), 0)
    QApplication.processEvents()
    QTest.qWait(20)
    assert labels() == ["B2", "A1", "A2", "B1"]
    assert win.thumbs.count() == 4
    # seçili sayfayı sağa döndür, sil, geri al, yinele
    win.thumbs.setCurrentRow(1)
    win.rotate_selected(90)
    assert win.ed.doc[1].rotation == 90
    win.ed.delete_pages([1])
    assert labels() == ["B2", "A2", "B1"]
    QTest.keyClick(win.view, Qt.Key_Z, Qt.ControlModifier)
    assert labels() == ["B2", "A1", "A2", "B1"] and win.ed.doc[1].rotation == 90
    QTest.keyClick(win.view, Qt.Key_Y, Qt.ControlModifier)
    assert labels() == ["B2", "A2", "B1"]
    shot(win, "sayfalar.png")


def test_ui_kayit_hatasi_baska_konum(win, files, tmp_path, monkeypatch):
    win.open_file(str(files["A"]))
    win.ed.add_image(0, (200, 200), files["stamp"].read_bytes())
    engel = tmp_path / "klasor_degil.txt"; engel.write_text("x")
    bad = str(engel / "x.pdf")          # her işletim sisteminde yazılamaz
    good = tmp_path / "iyi.pdf"
    paths = iter([bad, str(good)])
    monkeypatch.setattr(QFileDialog, "getSaveFileName", staticmethod(lambda *a, **k: (next(paths), "")))
    monkeypatch.setattr(QMessageBox, "critical", staticmethod(lambda *a, **k: QMessageBox.Yes))
    assert win.save()                 # önce hata, sonra başka konuma kaydetti
    assert good.exists() and win.ed.save_path == str(good)
    assert len(win.ed.overlays[0]) == 1


def test_ui_cikis_sorusu(win, files, monkeypatch):
    win.open_file(str(files["A"]))
    win.ed.rotate_pages([0], 90)
    seen = []

    def fake_exec(box):
        seen.append([b.text() for b in box.buttons()])
        box_btn = [b for b in box.buttons() if b.text() == "Vazgeç"][0]
        box_btn.click()
        return 0
    monkeypatch.setattr(QMessageBox, "exec", fake_exec)
    assert not win.close()            # Vazgeç => açık kalır
    assert set(seen[0]) == {"Kaydet", "Kaydetmeden çık", "Vazgeç"}
