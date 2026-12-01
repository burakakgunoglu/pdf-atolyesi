"""Adobe benzeri metin düzenleme: sayfadaki yazıları paragraf kutularına ayırır,
bir paragrafı (çok satırlı olabilir) yeni metin ve biçimle değiştirir.

Değiştirme her zaman önce belgenin kopyasında yapılır ve doğrulanır:
 * paragraf dışındaki hiçbir metin kaybolmamalı,
 * yeni metin belgeden birebir geri okunabilmeli.
Aksi hâlde asıl belgeye dokunulmaz ve neden Türkçe açıklanır.
"""
from __future__ import annotations

from dataclasses import dataclass, field, replace

import pymupdf

from .fonts import (FontChoice, bundled_choice, candidates_for, covers, normalize_family,
                    roundtrips, WINDOWS_FAMILIES)
from .geometry import rect_to_display
from .textedit import TextEditError, _find_cell, _rgb


# ----------------------------------------------------------------------------- veri
@dataclass
class Line:
    text: str
    bbox: pymupdf.Rect
    baseline: float
    size: float


@dataclass
class Paragraph:
    page_no: int
    index: int
    lines: list[Line]
    bbox: pymupdf.Rect
    text: str               # düzenleyicide gösterilecek metin (yumuşak satır sonları boşluk)
    size: float
    color: tuple
    font: str
    flags: int
    bold: bool
    italic: bool
    kind: str               # sans / serif / mono
    align: int              # 0 sol, 1 orta, 2 sağ
    line_gap: float         # taban çizgileri arası mesafe
    first_baseline: float
    avail: pymupdf.Rect     # yatayda genişleyebileceği alan
    cell: pymupdf.Rect | None = None

    @property
    def multi(self) -> bool:
        return len(self.lines) > 1


@dataclass
class Style:
    family: str = "orig"     # orig / sans / serif / mono / dejavu
    size: float = 11.0
    bold: bool = False
    italic: bool = False
    color: tuple = (0, 0, 0)
    align: int = 0


@dataclass
class ParaPlan:
    para: Paragraph
    lines: list[str]
    style: Style
    font: FontChoice
    xs: list[float] = field(default_factory=list)
    baselines: list[float] = field(default_factory=list)
    widths: list[float] = field(default_factory=list)
    area: pymupdf.Rect | None = None
    overflow: float = 0.0         # yatay taşma (pt)
    collisions: list[str] = field(default_factory=list)
    note: str = ""

    @property
    def text(self):
        return "\n".join(self.lines)


# ----------------------------------------------------------------------- paragraf bulma
def _kind_of(font: str) -> str:
    fam, _, _ = normalize_family(font)
    if fam in WINDOWS_FAMILIES:
        return WINDOWS_FAMILIES[fam][4] if WINDOWS_FAMILIES[fam][4] != "dejavu" else "sans"
    if any(k in fam for k in ("times", "serif", "roman", "garamond", "georgia", "cambria", "minion")):
        return "serif"
    if any(k in fam for k in ("courier", "mono", "consol")):
        return "mono"
    return "sans"


def _raw_lines(page):
    out = []
    d = page.get_text("dict", flags=pymupdf.TEXTFLAGS_DICT & ~pymupdf.TEXT_PRESERVE_IMAGES)
    for b in d["blocks"]:
        for l in b.get("lines", []):
            if tuple(round(v, 3) for v in l["dir"]) != (1, 0):
                continue
            spans = [s for s in l["spans"] if s["text"]]
            if not spans or not "".join(s["text"] for s in spans).strip():
                continue
            # aradaki boşluk büyükse (ör. tablo hücreleri aynı satırda) ayrı satırlara böl
            groups = [[spans[0]]]
            for s in spans[1:]:
                prev = groups[-1][-1]
                gap = s["bbox"][0] - prev["bbox"][2]
                if gap > max(prev["size"], s["size"]) * 1.5:
                    groups.append([s])
                else:
                    groups[-1].append(s)
            for g in groups:
                text = "".join(s["text"] for s in g).strip()
                if not text:
                    continue
                r = pymupdf.Rect(g[0]["bbox"])
                for s in g[1:]:
                    r |= pymupdf.Rect(s["bbox"])
                main = max(g, key=lambda s: len(s["text"].strip()))
                out.append((Line(text, r, main["origin"][1], main["size"]), main))
    out.sort(key=lambda t: (round(t[0].baseline, 1), t[0].bbox.x0))
    return out


def find_paragraphs(page: pymupdf.Page, page_no: int = 0) -> list[Paragraph]:
    raw = _raw_lines(page)
    groups: list[list] = []
    for ln, sp in raw:
        placed = False
        for g in reversed(groups):
            last, lsp = g[-1]
            if ln.baseline - last.baseline < 0.5:          # aynı taban çizgisi -> ayrı kutu
                continue
            vgap = ln.bbox.y0 - last.bbox.y1
            ov = min(ln.bbox.x1, last.bbox.x1) - max(ln.bbox.x0, last.bbox.x0)
            minw = min(ln.bbox.width, last.bbox.width)
            same_left = abs(ln.bbox.x0 - last.bbox.x0) < 2
            if (vgap < 0.8 * ln.size and vgap > -0.5 * ln.size
                    and abs(ln.size - last.size) < 0.15 * last.size
                    and (same_left or ov > 0.5 * minw)
                    and lsp["color"] == sp["color"]
                    and (lsp["flags"] & 16) == (sp["flags"] & 16)):
                g.append((ln, sp))
                placed = True
            break  # yalnızca en yakın (son) grubu dene
        if not placed:
            # en yakın grup değil ama aynı sütundaki bir önceki grup olabilir
            for g in reversed(groups):
                last, lsp = g[-1]
                if last.baseline >= ln.baseline - 0.5:
                    continue
                vgap = ln.bbox.y0 - last.bbox.y1
                ov = min(ln.bbox.x1, last.bbox.x1) - max(ln.bbox.x0, last.bbox.x0)
                if (0 <= vgap + 0.5 * ln.size < 1.3 * ln.size and abs(ln.bbox.x0 - last.bbox.x0) < 2
                        and abs(ln.size - last.size) < 0.15 * last.size and lsp["color"] == sp["color"]
                        and ov > 0):
                    g.append((ln, sp))
                    placed = True
                    break
        if not placed:
            groups.append([(ln, sp)])

    paras = []
    for i, g in enumerate(groups):
        lines = [x[0] for x in g]
        spans = [x[1] for x in g]
        main = max(spans, key=lambda s: len(s["text"]))
        bbox = pymupdf.Rect(lines[0].bbox)
        for l in lines[1:]:
            bbox |= l.bbox
        # yumuşak / sert satır sonu
        parts = []
        full = [l.bbox.width >= 0.85 * bbox.width for l in lines]
        wrapped = sum(full[:-1]) >= 2 or (len(lines) == 2 and full[0] and lines[1].bbox.width < 0.85 * bbox.width
                                          and len(lines[0].text) > 40)
        for k, l in enumerate(lines):
            parts.append(l.text)
            if k < len(lines) - 1:
                soft = wrapped and full[k]
                if soft and l.text.endswith("-"):
                    parts[-1] = l.text[:-1]
                    parts.append("")
                else:
                    parts.append(" " if soft else "\n")
        text = "".join(parts)
        gaps = [lines[k + 1].baseline - lines[k].baseline for k in range(len(lines) - 1)]
        gap = sorted(gaps)[len(gaps) // 2] if gaps else main["size"] * 1.2
        fam, b_, i_ = normalize_family(main["font"])
        bold = b_ or bool(main["flags"] & 16)
        italic = i_ or bool(main["flags"] & 2)
        align = 0
        if len(lines) > 1:
            x0s = [l.bbox.x0 for l in lines]
            x1s = [l.bbox.x1 for l in lines]
            cs = [(l.bbox.x0 + l.bbox.x1) / 2 for l in lines]
            if max(x0s) - min(x0s) < 2:
                align = 0
            elif max(x1s) - min(x1s) < 2:
                align = 2
            elif max(cs) - min(cs) < 2:
                align = 1
        cell = _find_cell(page, bbox)
        if cell is not None and len(lines) == 1:
            lg, rg = bbox.x0 - cell.x0, cell.x1 - bbox.x1
            if abs(lg - rg) < 2.5:
                align = 1
            elif rg < lg * 0.5:
                align = 2
        paras.append(Paragraph(page_no, i, lines, bbox, text, main["size"], _rgb(main["color"]),
                               main["font"], main["flags"], bold, italic, _kind_of(main["font"]),
                               align, gap, lines[0].baseline, bbox, cell))
    # yatay kullanılabilir alan
    W = page.cropbox.width
    for p in paras:
        if p.cell is not None:
            p.avail = pymupdf.Rect(p.cell.x0 + 1.5, p.bbox.y0, p.cell.x1 - 1.5, p.bbox.y1)
            continue
        left, right = 10.0, W - 10.0
        for q in paras:
            if q is p or q.bbox.y1 < p.bbox.y0 + 1 or q.bbox.y0 > p.bbox.y1 - 1:
                continue
            if q.bbox.x1 <= p.bbox.x0 + 0.5:
                left = max(left, q.bbox.x1 + 4)
            elif q.bbox.x0 >= p.bbox.x1 - 0.5:
                right = min(right, q.bbox.x0 - 4)
        p.avail = pymupdf.Rect(left, p.bbox.y0, right, p.bbox.y1)
    return paras


def paragraph_at(paras: list[Paragraph], pt) -> Paragraph | None:
    pt = pymupdf.Point(pt)
    best = None
    for p in paras:
        if (p.bbox + (-3, -3, 3, 3)).contains(pt):
            if best is None or p.bbox.get_area() < best.bbox.get_area():
                best = p
    return best


# ------------------------------------------------------------------------ yazı tipi
def default_style(p: Paragraph) -> Style:
    return Style("orig", round(p.size, 1), p.bold, p.italic, p.color, p.align)


def resolve_font(doc, page, p: Paragraph, style: Style, text: str) -> tuple[FontChoice, str]:
    same_style = style.bold == p.bold and style.italic == p.italic
    if style.family == "orig" and same_style:
        cands, note = candidates_for(doc, p.font, p.flags, page, text or p.text)
        if cands:
            return cands[0], note
    kind = p.kind if style.family == "orig" else style.family
    try:
        c = bundled_choice(kind, style.bold, style.italic)
    except FileNotFoundError:
        c = bundled_choice("sans", False, False)
    if covers(c.font(), text):
        c = bundled_choice("dejavu", style.bold, False)
    return c, ""


def wrap(text: str, font: pymupdf.Font, size: float, width: float) -> list[str]:
    out = []
    for hard in text.split("\n"):
        words = hard.split(" ")
        cur = ""
        for w in words:
            t = (cur + " " + w) if cur else w
            if cur and font.text_length(t, size) > width:
                out.append(cur)
                cur = w
            else:
                cur = t
        out.append(cur)
    return out


def default_width(p: Paragraph) -> float:
    if p.multi:
        return max(p.bbox.width, 20)
    if p.align == 0:
        return p.avail.x1 - p.bbox.x0
    if p.align == 2:
        return p.bbox.x1 - p.avail.x0
    mid = (p.bbox.x0 + p.bbox.x1) / 2
    return 2 * min(mid - p.avail.x0, p.avail.x1 - mid)


# --------------------------------------------------------------------------- plan
def make_plan(doc, page, p: Paragraph, lines: list[str], style: Style,
              others: list[Paragraph] | None = None) -> ParaPlan:
    text = "\n".join(lines)
    font, note = resolve_font(doc, page, p, style, text)
    f = font.font()
    size = style.size
    gap = p.line_gap * (size / p.size) if p.multi else size * 1.2
    asc_shift = 0.0
    pl = ParaPlan(p, lines, style, font, note=note)
    if p.multi:
        x_left, x_right = p.bbox.x0, max(p.bbox.x1, p.bbox.x0 + max(
            (f.text_length(l, size) for l in lines), default=0))
    else:
        x_left, x_right = p.bbox.x0, p.bbox.x1
    mid = (p.bbox.x0 + p.bbox.x1) / 2
    area = None
    for k, line in enumerate(lines):
        w = f.text_length(line, size)
        if style.align == 0:
            x = p.bbox.x0
        elif style.align == 2:
            x = p.bbox.x1 - w
        else:
            x = mid - w / 2
        y = p.first_baseline + asc_shift + k * gap
        pl.xs.append(x)
        pl.widths.append(w)
        pl.baselines.append(y)
        r = pymupdf.Rect(x, y - size * 0.95, x + w, y + size * 0.25)
        area = r if area is None else area | r
        pl.overflow = max(pl.overflow, p.avail.x0 - x, (x + w) - p.avail.x1)
    pl.overflow = max(0.0, pl.overflow)
    pl.area = area or pymupdf.Rect(p.bbox)
    for q in others or []:
        if q.index == p.index:
            continue
        if (pl.area + (0, 0.5, 0, -0.5)).intersects(q.bbox) and not p.bbox.contains(q.bbox):
            pl.collisions.append(q.text[:30])
    return pl


# ---------------------------------------------------------------------- uygulama
def _texts_outside(page, region: pymupdf.Rect):
    out = []
    d = page.get_text("dict")
    for b in d["blocks"]:
        for l in b.get("lines", []):
            for s in l["spans"]:
                if s["text"].strip() and not pymupdf.Rect(s["bbox"]).intersects(region):
                    out.append(s["text"].strip())
    return sorted(out)


def _squash(s):
    return "".join(s.split())


def trial(doc_bytes: bytes, pl: ParaPlan) -> tuple[pymupdf.Document, pymupdf.Pixmap]:
    p = pl.para
    tmp = pymupdf.open(stream=doc_bytes, filetype="pdf")
    page = tmp[p.page_no]
    region = pymupdf.Rect(p.bbox) | pl.area
    before = _texts_outside(page, region + (0, -0.5, 0, 0.5))
    try:
        for l in p.lines:
            h = l.bbox.height
            page.add_redact_annot(pymupdf.Rect(l.bbox.x0 + 0.3, l.bbox.y0 + h * 0.25,
                                               l.bbox.x1 - 0.3, l.bbox.y1 - h * 0.25), fill=None)
        page.apply_redactions(images=pymupdf.PDF_REDACT_IMAGE_NONE,
                              graphics=pymupdf.PDF_REDACT_LINE_ART_NONE,
                              text=pymupdf.PDF_REDACT_TEXT_REMOVE)
        fname = pl.font.key
        if pl.font.path:
            page.insert_font(fontname=fname, fontfile=pl.font.path)
        else:
            page.insert_font(fontname=fname, fontbuffer=pl.font.buffer)
        for line, x, y in zip(pl.lines, pl.xs, pl.baselines):
            if line.strip():
                page.insert_text((x, y), line, fontname=fname, fontsize=pl.style.size,
                                 color=pl.style.color)
    except Exception as e:  # noqa
        raise TextEditError(f"Metin değiştirilemedi: {e}")
    chk = pymupdf.open(stream=tmp.tobytes(), filetype="pdf")
    p2 = chk[p.page_no]
    after = _texts_outside(p2, region + (0, -0.5, 0, 0.5))
    lost = [x for x in before if x not in after]
    if lost:
        raise TextEditError("Bu yazının harfleri yakındaki başka metinlerle aynı çizim komutunda duruyor; "
                            "değişiklik şu metinleri de bozacaktı: “" + "”, “".join(lost[:3]) +
                            "”. Belgeye dokunulmadı.")
    got = p2.get_textbox(region + (-1, -1, 1, 1))
    if _squash(pl.text) not in _squash(got):
        raise TextEditError("Yeni metin yazıldıktan sonra belgeden birebir geri okunamadı "
                            "(yazı tipi bu karakterleri desteklemiyor olabilir). Belgeye dokunulmadı.")
    clip = rect_to_display(p2, region + (-25, -12, 25, 12)) & p2.rect
    return chk, p2.get_pixmap(dpi=144, clip=clip)
