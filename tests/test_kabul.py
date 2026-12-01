"""Teslim öncesi kabul testleri (çekirdek motor). Çalıştırma: python -m pytest -v tests"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

import pymupdf
import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_atolyesi.core.document import EditorDocument, SaveError, parse_ranges, merge_files  # noqa
from pdf_atolyesi.core import textedit  # noqa
from pdf_atolyesi.core.geometry import to_unrotated  # noqa
from tests.fixtures import build_all  # noqa


@pytest.fixture(scope="session")
def files(tmp_path_factory):
    return build_all(tmp_path_factory.mktemp("ornek"))


def poppler_text(path) -> str | None:
    """Bağımsız ikinci okuyucu (Poppler pdftotext) varsa onunla metni okur."""
    exe = shutil.which("pdftotext")
    if not exe:
        return None
    out = subprocess.run([exe, "-enc", "UTF-8", "-layout", str(path), "-"], capture_output=True).stdout
    return out.decode("utf-8", errors="replace")


def poppler_render(path, out_prefix, dpi=72) -> Path | None:
    exe = shutil.which("pdftoppm")
    if not exe:
        return None
    subprocess.run([exe, "-r", str(dpi), "-png", "-f", "1", "-l", "1", str(path), str(out_prefix)], check=True)
    cands = sorted(Path(out_prefix).parent.glob(Path(out_prefix).name + "*.png"))
    return cands[0]


# ---------------------------------------------------------------------------- 1
def test_1_tutar_degistir(files, tmp_path):
    src = files["offer"]
    original = src.read_bytes()
    ed = EditorDocument.open(str(src))
    page = ed.doc[0]
    hit = page.search_for("1.250 EUR")
    assert len(hit) == 1
    target = ed.find_text(0, hit[0].tl + (3, 4))         # çift tıklanan nokta
    assert target.text == "1.250 EUR"
    assert target.align == 2                             # sağa hizalı hücre algılandı
    fonts, note = ed.font_options(target, "1.450 EUR")
    plan = textedit.make_plan(target, "1.450 EUR", fonts[0])
    assert plan.fits
    ed.apply_text_edit(plan)
    out = tmp_path / "teklif_duzenlendi.pdf"
    ed.save(str(out))

    d = pymupdf.open(str(out))
    p = d[0]
    assert len(p.search_for("1.250 EUR")) == 0
    assert len(p.search_for("1.450 EUR")) == 1
    full = p.get_text()
    assert "1.250" not in full
    assert "İstanbul – Hamburg, 13,6 m tenteli" in full    # yandaki açıklama duruyor
    # yeni tutar o hücreden seçilip kopyalanabiliyor
    cell = pymupdf.Rect(450, 842 - 676 - 24 + 24, 545, 842 - 676 + 24)
    assert "1.450 EUR" in p.get_textbox(pymupdf.Rect(450, 142, 545, 166))
    # çizgiler ve zemin korunmuş: değişen pikseller yalnızca tutar alanında
    a = pymupdf.open(str(src))[0].get_pixmap(dpi=72)
    b = p.get_pixmap(dpi=72)
    ia = Image.frombytes("RGB", (a.width, a.height), a.samples)
    ib = Image.frombytes("RGB", (b.width, b.height), b.samples)
    from PIL import ImageChops
    box = ImageChops.difference(ia, ib).getbbox()
    assert box is not None
    assert box[0] >= 452 and box[2] <= 543 and box[1] >= 144 and box[3] <= 164, box
    assert ib.getpixel((470, 145))[2] > 240 and ib.getpixel((470, 145))[0] < 230   # açık mavi zemin
    # kaynak dosya değişmedi
    assert src.read_bytes() == original
    assert len(pymupdf.open(str(src))[0].search_for("1.250 EUR")) == 1
    # ikinci okuyucu
    t = poppler_text(out)
    if t is not None:
        assert "1.450 EUR" in t and "1.250 EUR" not in t


def test_1b_guvensiz_duzenleme_reddedilir(tmp_path):
    """Taranmış sayfada metin düzenleme belgeye dokunmadan Türkçe açıklama verir."""
    doc = pymupdf.open()
    doc.new_page()
    ed = EditorDocument(doc)
    before = ed._data
    with pytest.raises(textedit.TextEditError) as e:
        ed.find_text(0, (100, 100))
    assert "Metin ekle" in str(e.value)
    assert ed._data is before and not ed.can_undo()


def _color_bbox(img: Image.Image, pred):
    px = img.load()
    xs, ys = [], []
    for y in range(0, img.height):
        for x in range(0, img.width):
            if pred(px[x, y]):
                xs.append(x); ys.append(y)
    if not xs:
        return None
    return min(xs), min(ys), max(xs), max(ys)


# ---------------------------------------------------------------------------- 2
def test_2_dondurulmus_cmr_kase_ve_plaka(files, tmp_path):
    ed = EditorDocument.open(str(files["cmr"]))
    page = ed.doc[0]
    assert page.rotation == 90 and page.rect.width > page.rect.height   # ekranda yatay
    zoom = 1.5
    # %150 yakınlaştırmada ekranda tıklanan noktalar (piksel)
    text_click = (300 * zoom, 120 * zoom)
    stamp_click = (600 * zoom, 400 * zoom)
    ed.add_text(0, (text_click[0] / zoom, text_click[1] / zoom), "34 ABC 123", fontsize=18,
                color=(0, 0, 0.85))
    ed.add_image(0, (stamp_click[0] / zoom, stamp_click[1] / zoom), files["stamp"].read_bytes(),
                 width_pt=150)
    out = tmp_path / "cmr_duzenlendi.pdf"
    ed.save(str(out))

    d = pymupdf.open(str(out))
    assert d[0].rotation == 90
    assert len(d[0].search_for("34 ABC 123")) == 1
    renders = {}
    mp = d[0].get_pixmap(dpi=72)
    renders["mupdf"] = Image.frombytes("RGB", (mp.width, mp.height), mp.samples)
    pp = poppler_render(out, tmp_path / "pop")
    if pp:
        renders["poppler"] = Image.open(pp).convert("RGB")
    for name, img in renders.items():
        assert img.size[0] > img.size[1], name                        # yatay görünüm korunuyor
        red = _color_bbox(img, lambda p: p[0] > 180 and p[1] < 90 and p[2] < 90)
        assert red, name
        cx, cy = (red[0] + red[2]) / 2, (red[1] + red[3]) / 2
        assert abs(cx - 600) < 6 and abs(cy - 400) < 6, (name, red)
        assert red[2] - red[0] > red[3] - red[1], (name, "kaşe yan yatmış")  # kaşe dik
        blue = _color_bbox(img, lambda p: p[2] > 150 and p[0] < 80 and p[1] < 80)
        assert blue, name
        assert abs(blue[0] - 302) < 6 and abs(blue[1] - 124) < 8, (name, blue)
        assert blue[2] - blue[0] > blue[3] - blue[1], (name, "yazı dik değil")
    # baskı önizlemesi için kullanılan yol ile aynı: yazdırma çıktısı ui testinde ayrıca denetlenir


# ---------------------------------------------------------------------------- 3
def test_3_form_turkce(files, tmp_path):
    ed = EditorDocument.open(str(files["form"]))
    w = ed.widget_at(0, (100, 60))
    assert w and w.field_name == "adres"
    ed.set_field(0, "adres", "Iğdır, Şişli, Çeşme")
    ed.set_field(0, "teslim_alindi", True)
    out = tmp_path / "form_duzenlendi.pdf"
    ed.save(str(out))
    d = pymupdf.open(str(out))
    vals = {w.field_name: w.field_value for w in d[0].widgets()}
    assert vals["adres"] == "Iğdır, Şişli, Çeşme"
    assert vals["teslim_alindi"] not in ("Off", "", None, False)
    # başka bir kütüphane (pypdf) ile de oku
    try:
        import pypdf
        f = pypdf.PdfReader(str(out)).get_fields()
        assert f["adres"]["/V"] == "Iğdır, Şişli, Çeşme"
        assert f["teslim_alindi"]["/V"] != "/Off"
    except ImportError:
        pass
    t = poppler_text(out)
    if t is not None:
        assert "Iğdır, Şişli, Çeşme" in t


# ---------------------------------------------------------------------------- 4
def test_4_birlestir_tasi_ayir(files, tmp_path):
    data = merge_files([str(files["A"]), str(files["B"])])
    ed = EditorDocument.from_bytes(data, str(tmp_path / "birlesik.pdf"))
    labels = lambda d: [p.get_text().split("ETIKET:")[1].split()[0] for p in d]  # noqa
    assert labels(ed.doc) == ["A1", "A2", "B1", "B2"]
    ed.move_page(3, 0)
    assert labels(ed.doc) == ["B2", "A1", "A2", "B1"]
    assert parse_ranges("1,3-4", 4) == [0, 2, 3]
    out = tmp_path / "secim.pdf"
    ed.export_pages("1,3-4", str(out))
    assert labels(pymupdf.open(str(out))) == ["B2", "A2", "B1"]
    with pytest.raises(ValueError):
        parse_ranges("1,9", 4)


# ---------------------------------------------------------------------------- 5
def test_5_geri_al_yinele_ve_kayit_hatasi(files, tmp_path):
    ed = EditorDocument.open(str(files["A"]))
    ov = ed.add_image(0, (200, 200), files["stamp"].read_bytes())
    assert len(ed.overlays[0]) == 1
    ed.delete_pages([1])
    assert ed.page_count == 1
    ed.undo()                                   # sayfa silmeyi geri al
    assert ed.page_count == 2 and len(ed.overlays[0]) == 1
    ed.undo()                                   # kaşeyi geri al
    assert len(ed.overlays[0]) == 0
    ed.redo()
    assert len(ed.overlays[0]) == 1 and ed.overlays[0][0].id == ov.id
    ed.redo()
    assert ed.page_count == 1
    assert not ed.can_redo()

    # yazma izni olmayan konum
    if os.name != "nt" and os.geteuid() == 0:
        bad = "/proc/pdf_atolyesi_test/kayit.pdf"     # root için de yazılamaz
    elif os.name == "nt":
        engel = tmp_path / "klasor_degil.txt"; engel.write_text("x")   # dosyanın içine yazılamaz
        bad = str(engel / "kayit.pdf")
    else:
        ro = tmp_path / "salt_okunur"; ro.mkdir(); os.chmod(ro, 0o500)
        bad = str(ro / "kayit.pdf")
    with pytest.raises(SaveError) as e:
        ed.save(bad)
    assert "kaydedil" in str(e.value) or "izni" in str(e.value)
    assert ed.dirty and len(ed.overlays[0]) == 1 and ed.page_count == 1   # düzenlemeler duruyor
    good = tmp_path / "baska" / "kayit.pdf"; good.parent.mkdir()
    ed.save(str(good))
    d = pymupdf.open(str(good))
    assert d.page_count == 1 and len(d[0].get_images()) == 1
    assert not list(good.parent.glob("*.tmp"))


def test_onerilen_ad(files):
    ed = EditorDocument.open(str(files["offer"]))
    assert ed.suggested_name().endswith("teklif_duzenlendi.pdf")


def test_kalem_ve_vurgu_dondurulmus_sayfada(files, tmp_path):
    from pdf_atolyesi.core.geometry import to_unrotated as tu
    ed = EditorDocument.open(str(files["cmr"]))
    page = ed.doc[0]
    disp = [(100 + i * 10, 200) for i in range(20)]            # ekranda yatay çizgi
    ed.add_ink(0, [tuple(tu(page, p)) for p in disp], color=(0, 0, 1), width=3)
    ed2 = EditorDocument.open(str(files["offer"]))
    r = ed2.doc[0].search_for("Gümrük")[0]
    assert ed2.add_highlight(0, r + (-2, -2, 2, 2))
    out = tmp_path / "ink.pdf"
    ed.save(str(out))
    pm = pymupdf.open(str(out))[0].get_pixmap(dpi=72)
    img = Image.frombytes("RGB", (pm.width, pm.height), pm.samples)
    blue = _color_bbox(img, lambda p: p[2] > 150 and p[0] < 80 and p[1] < 80)
    assert blue and abs(blue[0] - 100) < 5 and abs(blue[1] - 200) < 5 and blue[2] > 280, blue
    assert len(ed2.doc[0].annots(types=[pymupdf.PDF_ANNOT_HIGHLIGHT]).__next__().vertices) >= 4


def test_kase_kitapligi(tmp_path):
    from pdf_atolyesi.core import stamps
    a = stamps.save_stamp(b"\x89PNG-1", "Firma Kaşesi.png", tmp_path)
    b = stamps.save_stamp(b"\x89PNG-1", "Firma Kaşesi.png", tmp_path)
    c = stamps.save_stamp(b"\x89PNG-2", "Firma Kaşesi.png", tmp_path)
    assert a == b and a != c and len(stamps.list_stamps(tmp_path)) == 2


def test_sigmayan_metin_ve_turkce_font_yedegi(files, tmp_path):
    ed = EditorDocument.open(str(files["offer"]))
    t = ed.find_text(0, ed.doc[0].search_for("180 EUR")[0].tl + (2, 4))
    fonts, _ = ed.font_options(t, "1.234.567,89 EUR + KDV")
    plan = textedit.make_plan(t, "1.234.567,89 EUR + KDV", fonts[0])
    assert not plan.fits and plan.suggested_size < t.size
    plan2 = textedit.make_plan(t, "1.234.567,89 EUR + KDV", fonts[0], size=plan.suggested_size)
    assert plan2.fits
    # gömülmemiş Helvetica + Türkçe karakter -> yedek yazı tipi
    doc = pymupdf.open()
    p = doc.new_page()
    p.insert_text((72, 100), "Teslim: Ankara", fontname="helv", fontsize=12)
    ed2 = EditorDocument(doc)
    t2 = ed2.find_text(0, (80, 96))
    fonts2, note = ed2.font_options(t2, "Teslim: Iğdır Şişli")
    assert "gömülmemiş" in note and fonts2
    ed2.apply_text_edit(textedit.make_plan(t2, "Teslim: Iğdır Şişli", fonts2[0]))
    out = tmp_path / "tr.pdf"
    ed2.save(str(out))
    q = pymupdf.open(str(out))[0]
    assert q.search_for("Iğdır Şişli") and not q.search_for("Ankara")


def test_bolunmez_bosluk_ureten_font_elenir(tmp_path, monkeypatch):
    """Windows Arial gibi boşluğu U+00A0 olarak çıkaran font önerilmemeli."""
    from pdf_atolyesi.core import fonts
    lib = str(fonts.BUNDLED_DIR / "LiberationSans-Regular.ttf")
    monkeypatch.setitem(fonts._rt_cache, lib, False)          # 'bozuk' gibi davran
    assert not fonts.roundtrips(lib)
    dv = str(fonts.BUNDLED_DIR / "DejaVuSans.ttf")
    assert fonts.roundtrips(dv)
