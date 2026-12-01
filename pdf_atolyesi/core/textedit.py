"""PDF içindeki mevcut tek satırlık metni değiştirme.

Yöntem: hedef satırın glifleri, çizgi ve görsellere dokunmayan bir "redaksiyon" ile
içerik akışından silinir; ardından yeni metin aynı taban çizgisine, aynı renk ve
puntoda yazılır. İşlem önce belgenin bir kopyasında denenir; başka bir metin
etkilenirse asıl belgeye dokunulmaz ve nedeni açıklanır.
"""
from __future__ import annotations

from dataclasses import dataclass, field

import pymupdf

from .fonts import FontChoice, candidates_for


class TextEditError(Exception):
    """Kullanıcıya Türkçe gösterilecek hata."""


@dataclass
class TextTarget:
    page_no: int
    text: str
    bbox: pymupdf.Rect          # döndürülmemiş koordinatlar
    origin: tuple               # taban çizgisi başlangıcı
    size: float
    color: tuple
    font: str
    flags: int
    cell: pymupdf.Rect | None   # metni çevreleyen tablo hücresi (varsa)
    avail: pymupdf.Rect         # yazının sığması gereken alan
    align: int                  # 0 sol, 1 orta, 2 sağ (tahmin)


def _rgb(c: int) -> tuple:
    return (((c >> 16) & 255) / 255, ((c >> 8) & 255) / 255, (c & 255) / 255)


def _lines(page):
    d = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    for b in d["blocks"]:
        for l in b.get("lines", []):
            yield l


def find_target(page: pymupdf.Page, point, page_no: int = 0) -> TextTarget:
    """`point` döndürülmemiş koordinatlarda. Tıklanan satırı bulur ya da açıklamalı hata verir."""
    pt = pymupdf.Point(point)
    lines = list(_lines(page))
    if not any(s["text"].strip() for l in lines for s in l["spans"]):
        raise TextEditError("Bu sayfada seçilebilir metin yok (taranmış görüntü olabilir). "
                            "Yazı eklemek için “Metin ekle” aracını kullanın.")
    hit = None
    for l in lines:
        r = pymupdf.Rect(l["bbox"])
        if (r + (-2, -2, 2, 2)).contains(pt) and "".join(s["text"] for s in l["spans"]).strip():
            hit = l
            break
    if hit is None:
        raise TextEditError("Tıklanan yerde düzenlenebilir bir metin satırı bulunamadı. "
                            "Lütfen doğrudan yazının üzerine çift tıklayın.")
    spans = [s for s in hit["spans"] if s["text"]]
    # Satırda farklı biçimler varsa yalnızca tıklanan parçayı al
    uniform = len({(s["font"], round(s["size"], 1), s["color"]) for s in spans}) == 1
    if not uniform:
        spans = [s for s in spans if (pymupdf.Rect(s["bbox"]) + (-1, -2, 1, 2)).contains(pt)] or spans[:1]
        # bitişik aynı biçimdeki parçaları birleştir
    if tuple(round(v, 3) for v in hit["dir"]) != (1, 0):
        raise TextEditError("Bu metin eğik ya da dikey yazılmış. Güvenilir biçimde değiştirilemez; "
                            "eskisini vurgulayıp “Metin ekle” ile yenisini yazabilirsiniz.")
    s0 = spans[0]
    if "Type3" in s0["font"] or s0["font"].startswith("T3"):
        raise TextEditError("Bu metin Type3 (çizim tabanlı) bir yazı tipiyle oluşturulmuş; "
                            "harfleri güvenilir biçimde değiştirilemez.")
    text = "".join(s["text"] for s in spans)
    bbox = pymupdf.Rect(spans[0]["bbox"])
    for s in spans[1:]:
        bbox |= pymupdf.Rect(s["bbox"])
    if s0.get("alpha", 255) == 0 or (s0["flags"] & 0) or text.strip() == "":
        raise TextEditError("Bu metin görünmez katmanda (ör. OCR katmanı); düzenlenemez.")

    cell = _find_cell(page, bbox)
    avail = _available(page, bbox, cell, lines, hit)
    align = 0
    if cell is not None:
        lg, rg = bbox.x0 - cell.x0, cell.x1 - bbox.x1
        if abs(lg - rg) < 2.5:
            align = 1
        elif rg < lg * 0.5:
            align = 2
    return TextTarget(page_no=page_no, text=text, bbox=bbox, origin=tuple(s0["origin"]),
                      size=s0["size"], color=_rgb(s0["color"]), font=s0["font"],
                      flags=s0["flags"], cell=cell, avail=avail, align=align)


def _find_cell(page, bbox: pymupdf.Rect):
    best = None
    try:
        drawings = page.get_drawings()
    except Exception:
        return None
    for d in drawings:
        cands = [pymupdf.Rect(d["rect"])]
        for it in d["items"]:
            if it[0] == "re":
                cands.append(pymupdf.Rect(it[1]))
        for r in cands:
            if r.width < 2 or r.height < 2:
                continue
            if r.contains(bbox + (1, 1, -1, -1)) and r.height < bbox.height * 6:
                if best is None or r.get_area() < best.get_area():
                    best = r
    return best


def _available(page, bbox, cell, lines, hit) -> pymupdf.Rect:
    if cell is not None:
        return pymupdf.Rect(cell.x0 + 1.5, bbox.y0, cell.x1 - 1.5, bbox.y1)
    left, right = page.rect.x0 + 10, max(page.cropbox.width, page.cropbox.height) - 10
    right = page.cropbox.width - 10
    for l in lines:
        if l is hit:
            continue
        r = pymupdf.Rect(l["bbox"])
        if r.y1 < bbox.y0 + 1 or r.y0 > bbox.y1 - 1:
            continue
        if r.x1 <= bbox.x0 + 0.5:
            left = max(left, r.x1 + 3)
        elif r.x0 >= bbox.x1 - 0.5:
            right = min(right, r.x0 - 3)
    return pymupdf.Rect(left, bbox.y0, right, bbox.y1)


@dataclass
class EditPlan:
    target: TextTarget
    new_text: str
    font: FontChoice
    size: float
    align: int
    color: tuple
    x: float = 0.0
    width: float = 0.0
    fits: bool = True
    overflow: float = 0.0
    suggested_size: float = 0.0


def font_options(doc, page, target: TextTarget, new_text: str):
    return candidates_for(doc, target.font, target.flags, page, new_text or target.text)


def make_plan(target: TextTarget, new_text: str, font: FontChoice, size: float | None = None,
              align: int | None = None, color: tuple | None = None) -> EditPlan:
    if "\n" in new_text:
        raise TextEditError("Yalnızca tek satırlık metin değiştirilebilir.")
    size = size or target.size
    align = target.align if align is None else align
    f = font.font()
    w = f.text_length(new_text, size)
    a = target.avail
    if align == 0:
        x = target.bbox.x0
    elif align == 2:
        x = target.bbox.x1 - w
    else:
        x = (target.bbox.x0 + target.bbox.x1) / 2 - w / 2
    over = max(0.0, a.x0 - x) + max(0.0, (x + w) - a.x1)
    fits = over < 0.5
    sugg = size
    if not fits and w > 0:
        # sabit kalan kenara göre kullanılabilir genişlik
        if align == 0:
            space = a.x1 - target.bbox.x0
        elif align == 2:
            space = target.bbox.x1 - a.x0
        else:
            mid = (target.bbox.x0 + target.bbox.x1) / 2
            space = 2 * min(mid - a.x0, a.x1 - mid)
        import math
        sugg = max(4.0, math.floor(size * space / w * 10) / 10 - 0.1)
        sugg = min(sugg, size)
    return EditPlan(target, new_text, font, size, align, color or target.color, x, w, fits, over, sugg)


def _apply_on_page(page: pymupdf.Page, plan: EditPlan):
    t = plan.target
    r = t.bbox
    hgt = r.height
    rr = pymupdf.Rect(r.x0 + 0.3, r.y0 + hgt * 0.25, r.x1 - 0.3, r.y1 - hgt * 0.25)
    page.add_redact_annot(rr, fill=None, cross_out=False)
    page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                          graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                          text=pymupdf.PDF_REDACT_TEXT_REMOVE)
    if plan.new_text.strip():
        fname = plan.font.key
        if plan.font.path:
            page.insert_font(fontname=fname, fontfile=plan.font.path)
        else:
            page.insert_font(fontname=fname, fontbuffer=plan.font.buffer)
        page.insert_text((plan.x, t.origin[1]), plan.new_text, fontname=fname,
                         fontsize=plan.size, color=plan.color)


def _texts_except(page, bbox):
    out = []
    for l in _lines(page):
        for s in l["spans"]:
            if s["text"].strip() and not pymupdf.Rect(s["bbox"]).intersects(bbox):
                out.append(s["text"].strip())
    return sorted(out)


def trial(doc_bytes: bytes, plan: EditPlan) -> tuple[pymupdf.Document, pymupdf.Pixmap | None]:
    """Değişikliği kopya belgede dener; güvenli değilse TextEditError fırlatır.
    Kopya belgeyi ve hücre çevresinin önizleme görüntüsünü döndürür."""
    t = plan.target
    tmp = pymupdf.open(stream=doc_bytes, filetype="pdf")
    page = tmp[t.page_no]
    before_other = _texts_except(page, t.bbox)
    try:
        _apply_on_page(page, plan)
    except Exception as e:  # noqa
        raise TextEditError(f"Metin değiştirilemedi: {e}")
    # yeniden yükleyip doğrula
    data = tmp.tobytes()
    chk = pymupdf.open(stream=data, filetype="pdf")
    p2 = chk[t.page_no]
    area = t.bbox | pymupdf.Rect(plan.x, t.bbox.y0, plan.x + plan.width, t.bbox.y1)
    after_other = _texts_except(p2, area + (0, -0.5, 0, 0.5))
    lost = [x for x in before_other if x not in after_other]
    if lost:
        raise TextEditError("Bu satırın glifleri yakındaki başka metinlerle aynı çizim komutunda "
                            "duruyor; değişiklik şu metinleri de bozacaktı: “" + "”, “".join(lost[:3]) +
                            "”. Belgeye dokunulmadı.")
    if plan.new_text.strip():
        got = " ".join(s["text"] for l in _lines(p2) for s in l["spans"]
                       if pymupdf.Rect(s["bbox"]).intersects(area))
        if plan.new_text.strip() not in got.replace("  ", " "):
            raise TextEditError("Yeni metin yazıldıktan sonra belgeden geri okunamadı "
                                "(yazı tipi bu karakterleri desteklemiyor olabilir). Belgeye dokunulmadı.")
    from .geometry import rect_to_display
    clip = (t.cell or (t.avail + (-10, -6, 10, 6))) + (-20, -12, 20, 12)
    clip = rect_to_display(p2, clip) & p2.rect
    pix = p2.get_pixmap(dpi=144, clip=clip)
    return chk, pix
