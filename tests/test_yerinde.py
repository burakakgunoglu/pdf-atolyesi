"""Sayfada yerinde (Adobe benzeri) düzenleme arayüz testleri."""
from __future__ import annotations

import os
import sys
from pathlib import Path

os.environ.setdefault("QT_QPA_PLATFORM", "offscreen")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import pymupdf  # noqa: E402
import pytest  # noqa: E402
from PySide6.QtCore import Qt  # noqa: E402
from PySide6.QtGui import QTextCursor  # noqa: E402
from PySide6.QtTest import QTest  # noqa: E402
from PySide6.QtWidgets import QApplication  # noqa: E402

from pdf_atolyesi.ui.main_window import MainWindow  # noqa: E402
from pdf_atolyesi.ui.page_view import ParaBox  # noqa: E402
from tests.fixtures import build_all  # noqa: E402
from tests.test_arayuz import SHOTS, scene_to_view  # noqa: E402


@pytest.fixture(scope="module")
def app():
    a = QApplication.instance() or QApplication([])
    yield a


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return build_all(tmp_path_factory.mktemp("yerinde"))


@pytest.fixture
def win(app):
    w = MainWindow()
    w.resize(1280, 860)
    w.show()
    QTest.qWaitForWindowExposed(w)
    yield w
    if w.ed:
        w.ed.dirty = False
    w.view.end_session(commit=False)
    w.close()


def _start(win, path, startswith, zoom=1.5, offset=(12, 5)):
    win.open_file(str(path))
    QTest.qWait(30)                       # açılıştaki "genişliğe sığdır" bitsin
    win.set_zoom(zoom)
    win.set_tool("edit_text")
    boxes = [i for i in win.view.scene().items() if isinstance(i, ParaBox)]
    assert len(boxes) == len(win.ed.paragraphs(0))
    p = [b for b in boxes if b.para.text.startswith(startswith)][0].para
    pt = scene_to_view(win, (p.bbox.x0 + offset[0]) * zoom, (p.bbox.y0 + offset[1]) * zoom)
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, pt)
    s = win.view.session
    assert s is not None and s.active and s.bar.isVisible()
    return p, s


def type_text(widget, text):
    """Türkçe karakterler dahil gerçek klavye olayları gönderir."""
    from PySide6.QtGui import QKeyEvent
    from PySide6.QtCore import QEvent
    for ch in text:
        for t in (QEvent.KeyPress, QEvent.KeyRelease):
            QApplication.sendEvent(widget, QKeyEvent(t, 0, Qt.NoModifier, ch))
    QApplication.processEvents()


def test_yerinde_paragraf_duzenle(win, files):
    p, s = _start(win, files["letter"], "Sayın yetkili")
    # Qt düzenleyicisinin ilk satırı PDF'teki taban çizgisiyle hizalı mı?
    lay = s.item.document().firstBlock().layout()
    ln = lay.lineAt(0)
    base_scene = s.item.pos().y() + ln.y() + ln.ascent() + max(0.0, ln.height() - ln.ascent() - ln.descent())
    assert abs(base_scene - p.first_baseline * 1.5) < 1.0
    assert abs(s.item.pos().x() - p.bbox.x0 * 1.5) < 1.0
    # görünen satırlar özgün satırlarla aynı
    assert s.lines() == [l.text for l in p.lines]
    c = s.item.document().find("12 Aralık")
    s.item.setTextCursor(c)
    type_text(win.view.viewport(), "15 Aralık")
    assert "15 Aralık" in s.item.toPlainText()
    c = s.item.textCursor()
    c.movePosition(QTextCursor.End)
    s.item.setTextCursor(c)
    type_text(win.view.viewport(), " Teklif 30 gün geçerlidir.")
    SHOTS.mkdir(parents=True, exist_ok=True)
    win.grab().save(str(SHOTS / "yerinde_duzenleme.png"))
    QTest.keyClick(win.view.viewport(), Qt.Key_Return, Qt.ControlModifier)
    QApplication.processEvents()
    QTest.qWait(50)
    assert win.view.session is None
    txt = win.ed.doc[0].get_text()
    print("SONUC:", repr(txt))
    flat = " ".join(txt.split())
    assert "15 Aralık" in flat and "12 Aralık" not in flat and "30 gün geçerlidir." in flat
    assert "Saygılarımızla," in txt and "Barbaros Bulvarı No: 12" in txt
    win.grab().save(str(SHOTS / "yerinde_sonra.png"))
    QTest.keyClick(win.view.viewport(), Qt.Key_Z, Qt.ControlModifier)
    assert "12 Aralık" in win.ed.doc[0].get_text()


def test_bicim_cubugu_kalin_renk_hizalama(win, files):
    p, s = _start(win, files["offer"], "1.250", zoom=1.0, offset=(5, 4))
    assert s.bar.aligns.checkedId() == 2                  # sağa hizalı algılandı
    c = s.item.document().find("1.250")
    s.item.setTextCursor(c)
    type_text(win.view.viewport(), "1.450")
    s.bar.bold.setChecked(True)
    s.bar._color((0.8, 0, 0))
    win.grab().save(str(SHOTS / "bicim_cubugu.png"))
    s.bar.ok.click()
    QApplication.processEvents()
    page = win.ed.doc[0]
    assert len(page.search_for("1.450 EUR")) == 1 and not page.search_for("1.250 EUR")
    sp = [s_ for b in page.get_text("dict")["blocks"] for l in b.get("lines", []) for s_ in l["spans"]
          if "1.450" in s_["text"]][0]
    assert "Bold" in sp["font"] and sp["color"] == 0xCC0000
    assert abs(sp["bbox"][2] - p.bbox.x1) < 1.0          # sağ kenar sabit


def test_esc_vazgec_ve_disari_tiklama(win, files):
    p, s = _start(win, files["letter"], "Saygılarımızla")
    type_text(win.view.viewport(), "XYZ")
    QTest.keyClick(win.view.viewport(), Qt.Key_Escape)
    assert win.view.session is None and not win.ed.can_undo()
    p, s = _start(win, files["letter"], "Saygılarımızla")
    c = s.item.textCursor(); c.movePosition(QTextCursor.End); s.item.setTextCursor(c)
    type_text(win.view.viewport(), " Burak")
    # boş bir yere tıklamak kaydeder
    QTest.mouseClick(win.view.viewport(), Qt.LeftButton, Qt.NoModifier, scene_to_view(win, 500 * 1.5, 500 * 1.5))
    assert win.view.session is None
    assert "Saygılarımızla, Burak" in win.ed.doc[0].get_text()
