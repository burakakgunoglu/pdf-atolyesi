"""Kabul testleri için örnek belgeler üretir (teklif, döndürülmüş taranmış CMR, form, A/B PDF'leri, kaşe)."""
from __future__ import annotations

import io
from pathlib import Path

import pymupdf
from PIL import Image, ImageDraw, ImageFont

FONT = Path(__file__).resolve().parent.parent / "pdf_atolyesi" / "fonts" / "LiberationSans-Regular.ttf"


def make_offer(path: Path):
    """Gömülü alt-küme fontlu, çizgili ve zemin renkli tablo içeren teklif (reportlab ile)."""
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    pdfmetrics.registerFont(TTFont("LibSans", str(FONT)))
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFont("LibSans", 16)
    c.drawString(50, 780, "MSG Lojistik – Nakliye Teklifi")
    rows = [("Hizmet", "Açıklama", "Tutar"),
            ("Nakliye", "İstanbul – Hamburg, 13,6 m tenteli", "1.250 EUR"),
            ("Gümrük", "İhracat beyannamesi", "180 EUR")]
    y = 700
    for i, r in enumerate(rows):
        c.setFillColorRGB(0.85, 0.92, 1) if i == 1 else c.setFillColorRGB(1, 1, 1)
        c.rect(50, y, 495, 24, fill=1, stroke=0)
        c.setStrokeColorRGB(0, 0, 0)
        c.rect(50, y, 100, 24); c.rect(150, y, 300, 24); c.rect(450, y, 95, 24)
        c.setFillColorRGB(0.1, 0.1, 0.5) if i == 1 else c.setFillColorRGB(0, 0, 0)
        c.setFont("LibSans", 11)
        c.drawString(55, y + 8, r[0]); c.drawString(155, y + 8, r[1]); c.drawRightString(540, y + 8, r[2])
        y -= 24
    c.save()


def make_letter(path: Path):
    """Çok satırlı paragraf, adres satırları ve kalın başlık içeren yazı."""
    from reportlab.pdfgen import canvas
    from reportlab.pdfbase import pdfmetrics
    from reportlab.pdfbase.ttfonts import TTFont
    fd = FONT.parent
    pdfmetrics.registerFont(TTFont("LibSans", str(FONT)))
    pdfmetrics.registerFont(TTFont("LibSansB", str(fd / "LiberationSans-Bold.ttf")))
    c = canvas.Canvas(str(path), pagesize=(595, 842))
    c.setFont("LibSansB", 14)
    c.drawString(60, 780, "Navlun Teklifi Hakkında")
    c.setFont("LibSans", 11)
    for k, t in enumerate(["MSG Lojistik A.Ş.", "Barbaros Bulvarı No: 12", "Beşiktaş / İstanbul"]):
        c.drawString(60, 740 - k * 14, t)
    para = ("Sayın yetkili, 12 Aralık tarihli yükleme için İstanbul çıkışlı Hamburg teslimli "
            "komple tır taşıması teklifimiz aşağıda bilgilerinize sunulmuştur. Fiyatlarımıza "
            "navlun, sigorta ve gümrük işlemleri dahildir; KDV hariçtir.")
    words, line, y = para.split(), "", 680
    for w in words:
        t = (line + " " + w).strip()
        if pdfmetrics.stringWidth(t, "LibSans", 11) > 380:
            c.drawString(60, y, line); y -= 14; line = w
        else:
            line = t
    c.drawString(60, y, line)
    c.drawString(60, y - 40, "Saygılarımızla,")
    c.save()


def make_scanned_cmr(path: Path):
    """Yalnızca görüntüden oluşan, 90 derece döndürülmüş CMR sayfası."""
    img = Image.new("RGB", (1240, 1754), (245, 245, 240))
    d = ImageDraw.Draw(img)
    f = ImageFont.truetype(str(FONT), 40)
    d.text((80, 80), "CMR - ULUSLARARASI TAŞIMA SENEDİ", fill=(60, 60, 60), font=f)
    for k in range(12):
        d.rectangle((80, 200 + k * 120, 1160, 300 + k * 120), outline=(90, 90, 90), width=3)
    d.text((100, 230), "Plaka:", fill=(60, 60, 60), font=f)
    buf = io.BytesIO(); img.save(buf, "JPEG", quality=80)
    doc = pymupdf.open()
    page = doc.new_page(width=595, height=842)
    page.insert_image(page.rect, stream=buf.getvalue())
    page.set_rotation(90)
    doc.save(str(path))


def make_form(path: Path):
    doc = pymupdf.open()
    page = doc.new_page()
    page.insert_text((50, 45), "Teslim adresi:", fontsize=11)
    w = pymupdf.Widget()
    w.field_type = pymupdf.PDF_WIDGET_TYPE_TEXT
    w.field_name = "adres"
    w.rect = pymupdf.Rect(50, 50, 350, 72)
    w.text_fontsize = 11
    page.add_widget(w)
    c = pymupdf.Widget()
    c.field_type = pymupdf.PDF_WIDGET_TYPE_CHECKBOX
    c.field_name = "teslim_alindi"
    c.rect = pymupdf.Rect(50, 90, 64, 104)
    page.add_widget(c)
    doc.save(str(path))


def make_labeled(path: Path, labels):
    doc = pymupdf.open()
    for lab in labels:
        p = doc.new_page()
        p.insert_text((250, 400), lab, fontsize=60)
        p.insert_text((50, 60), "ETIKET:" + lab, fontsize=10)
    doc.save(str(path))


def make_stamp(path: Path):
    im = Image.new("RGBA", (300, 150), (0, 0, 0, 0))
    d = ImageDraw.Draw(im)
    d.ellipse((6, 6, 294, 144), outline=(220, 0, 0, 255), width=10)
    d.text((95, 55), "MSG KAŞE", fill=(220, 0, 0, 255), font=ImageFont.truetype(str(FONT), 30))
    im.save(path)


def build_all(folder: Path) -> dict:
    folder.mkdir(parents=True, exist_ok=True)
    files = {
        "offer": folder / "teklif.pdf",
        "cmr": folder / "cmr_taranmis.pdf",
        "form": folder / "form.pdf",
        "A": folder / "A.pdf",
        "B": folder / "B.pdf",
        "stamp": folder / "kase.png",
        "letter": folder / "yazi.pdf",
    }
    make_letter(files["letter"])
    make_offer(files["offer"])
    make_scanned_cmr(files["cmr"])
    make_form(files["form"])
    make_labeled(files["A"], ["A1", "A2"])
    make_labeled(files["B"], ["B1", "B2"])
    make_stamp(files["stamp"])
    return files


if __name__ == "__main__":
    import sys
    print(build_all(Path(sys.argv[1] if len(sys.argv) > 1 else "ornekler")))
