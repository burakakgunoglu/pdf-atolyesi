"""Adobe benzeri paragraf düzenleme testleri (motor)."""
from __future__ import annotations

import sys
from pathlib import Path

import pymupdf
import pytest
from PIL import Image, ImageChops

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_atolyesi.core.document import EditorDocument  # noqa
from pdf_atolyesi.core import textblocks as tb  # noqa
from pdf_atolyesi.core.textedit import TextEditError  # noqa
from tests.fixtures import build_all  # noqa


@pytest.fixture(scope="module")
def files(tmp_path_factory):
    return build_all(tmp_path_factory.mktemp("para"))


def _para(ed, text_start):
    return [p for p in ed.paragraphs(0) if p.text.startswith(text_start)][0]


def test_tablo_hucreleri_ayri_kutular(files):
    ed = EditorDocument.open(str(files["offer"]))
    texts = [p.text for p in ed.paragraphs(0)]
    assert "1.250 EUR" in texts and "Nakliye" in texts and "İstanbul – Hamburg, 13,6 m tenteli" in texts


def test_tutar_paragraf_yolundan(files, tmp_path):
    ed = EditorDocument.open(str(files["offer"]))
    p = _para(ed, "1.250")
    assert p.align == 2
    st = tb.default_style(p)
    plan = ed.plan_paragraph(p, ["1.450 EUR"], st)
    assert plan.overflow == 0 and not plan.collisions
    ed.apply_paragraph_edit(plan)
    out = tmp_path / "t.pdf"
    ed.save(str(out))
    q = pymupdf.open(str(out))[0]
    assert len(q.search_for("1.450 EUR")) == 1 and not q.search_for("1.250 EUR")
    a = pymupdf.open(str(files["offer"]))[0].get_pixmap(dpi=72)
    b = q.get_pixmap(dpi=72)
    box = ImageChops.difference(Image.frombytes("RGB", (a.width, a.height), a.samples),
                                Image.frombytes("RGB", (b.width, b.height), b.samples)).getbbox()
    assert box[0] >= 452 and box[2] <= 543, box            # sağ kenar korunmuş, çizgiler sağlam


def test_paragraf_yeniden_akar(files, tmp_path):
    ed = EditorDocument.open(str(files["letter"]))
    p = _para(ed, "Sayın yetkili")
    new = p.text.replace("12 Aralık", "15 Aralık").replace("KDV hariçtir.",
                                                             "KDV hariçtir. Teklif 30 gün geçerlidir.")
    st = tb.default_style(p)
    lines = tb.wrap(new, tb.resolve_font(ed.doc, ed.doc[0], p, st, new)[0].font(), st.size, tb.default_width(p))
    assert len(lines) >= 3
    plan = ed.plan_paragraph(p, lines, st)
    assert plan.overflow == 0
    assert any("Saygılarımızla" in c for c in plan.collisions) is False
    ed.apply_paragraph_edit(plan)
    out = tmp_path / "y.pdf"
    ed.save(str(out))
    q = pymupdf.open(str(out))[0]
    txt = q.get_text()
    assert "15 Aralık" in txt and "12 Aralık" not in txt and "30 gün geçerlidir" in txt
    for keep in ("Navlun Teklifi Hakkında", "Barbaros Bulvarı No: 12", "Saygılarımızla,"):
        assert keep in txt
    assert q.search_for("teklifimiz aşağıda")                  # kelime araması çalışıyor
    # satırlar aynı sol kenardan ve aynı aralıkla
    ps = [x for x in tb.find_paragraphs(q) if "15 Aralık" in x.text][0]
    assert abs(ps.bbox.x0 - p.bbox.x0) < 0.5 and abs(ps.line_gap - p.line_gap) < 0.5


def test_kalin_italik_ve_satir_sonlari(files, tmp_path):
    ed = EditorDocument.open(str(files["letter"]))
    h = _para(ed, "Navlun")
    assert h.bold
    st = tb.default_style(h)
    st.bold, st.italic = False, True
    plan = ed.plan_paragraph(h, ["Navlun Teklifi (güncel)"], st)
    assert "Italic" in plan.font.path and "Bold" not in plan.font.path
    ed.apply_paragraph_edit(plan)
    adr = _para(ed, "MSG Lojistik")
    assert adr.text.count("\n") == 2                           # adres satırları ayrı kalır
    st2 = tb.default_style(adr)
    plan2 = ed.plan_paragraph(adr, adr.text.replace("No: 12", "No: 14").split("\n"), st2)
    ed.apply_paragraph_edit(plan2)
    out = tmp_path / "k.pdf"
    ed.save(str(out))
    q = pymupdf.open(str(out))[0]
    fonts = {s["font"]: s["text"] for b in q.get_text("dict")["blocks"] for l in b.get("lines", [])
             for s in l["spans"]}
    assert any("Italic" in f and "güncel" in t for f, t in fonts.items()), fonts
    assert "Barbaros Bulvarı No: 14" in q.get_text()
    ed.undo(); ed.undo()
    assert "Navlun Teklifi Hakkında" in ed.doc[0].get_text()


def test_carpisma_uyarisi(files):
    ed = EditorDocument.open(str(files["letter"]))
    p = _para(ed, "Sayın yetkili")
    st = tb.default_style(p)
    long = p.text + " " + " ".join(["Ek madde metni"] * 30)
    lines = tb.wrap(long, tb.resolve_font(ed.doc, ed.doc[0], p, st, long)[0].font(), st.size, tb.default_width(p))
    plan = ed.plan_paragraph(p, lines, st)
    assert any("Saygılarımızla" in c for c in plan.collisions)
