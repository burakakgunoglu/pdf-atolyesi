"""Düzenlenen belgenin modeli: PDF + taşınabilir eklemeler + geri al/yinele + güvenli kayıt."""
from __future__ import annotations

import os
import re
import tempfile
from dataclasses import dataclass
from pathlib import Path

import pymupdf

from .overlays import Overlay, TextOverlay, ImageOverlay, clone_overlays
from . import textedit, textblocks
from .geometry import to_unrotated

UNDO_LIMIT = 40


class SaveError(Exception):
    pass


class PageRangeError(ValueError):
    pass


@dataclass
class _State:
    data: bytes
    overlays: list
    label: str


def parse_ranges(spec: str, page_count: int) -> list[int]:
    """'1,3-5' -> [0, 2, 3, 4] (sıfır tabanlı). Hatalı girişte Türkçe hata verir."""
    spec = spec.replace(" ", "").replace(";", ",")
    if not spec:
        raise PageRangeError("Sayfa aralığı boş.")
    out: list[int] = []
    for part in spec.split(","):
        if not part:
            continue
        m = re.fullmatch(r"(\d+)(?:-(\d+))?", part)
        if not m:
            raise PageRangeError(f"Anlaşılamayan aralık: “{part}”. Örnek: 1,3-5")
        a = int(m.group(1))
        b = int(m.group(2) or a)
        if a < 1 or b < 1 or a > page_count or b > page_count:
            raise PageRangeError(f"“{part}” belgede yok. Belge {page_count} sayfa.")
        step = 1 if b >= a else -1
        out.extend(i - 1 for i in range(a, b + step, step))
    if not out:
        raise PageRangeError("Hiç sayfa seçilmedi.")
    return out


def open_pdf_bytes(path: str, password: str | None = None) -> pymupdf.Document:
    data = Path(path).read_bytes()
    doc = pymupdf.open(stream=data, filetype="pdf")
    if doc.needs_pass:
        if not password or not doc.authenticate(password):
            raise PermissionError("Şifre gerekli")
    return doc


class EditorDocument:
    def __init__(self, doc: pymupdf.Document, source_path: str | None = None):
        if doc.needs_pass:
            raise PermissionError("Şifre gerekli")
        if doc.is_encrypted or doc.needs_pass:
            doc = pymupdf.open(stream=doc.tobytes(encryption=pymupdf.PDF_ENCRYPT_NONE), filetype="pdf")
        self.doc = doc
        self.source_path = source_path
        self.save_path: str | None = None
        self._data = doc.tobytes()
        self.overlays: list[list[Overlay]] = [[] for _ in range(doc.page_count)]
        self._undo: list[_State] = []
        self._redo: list[_State] = []
        self.dirty = False
        self.listeners = []

    # ------------------------------------------------------------------ açılış
    @classmethod
    def open(cls, path: str, password: str | None = None) -> "EditorDocument":
        return cls(open_pdf_bytes(path, password), source_path=path)

    @classmethod
    def from_bytes(cls, data: bytes, name: str | None = None) -> "EditorDocument":
        return cls(pymupdf.open(stream=data, filetype="pdf"), source_path=name)

    @property
    def page_count(self) -> int:
        return self.doc.page_count

    # ------------------------------------------------------------ geri al / yinele
    def _state(self, label="") -> _State:
        return _State(self._data, clone_overlays(self.overlays), label)

    def _checkpoint(self, label: str):
        self._undo.append(self._state(label))
        if len(self._undo) > UNDO_LIMIT:
            self._undo.pop(0)
        self._redo.clear()

    def _doc_changed(self):
        self._data = self.doc.tobytes()
        self._touch()

    def _touch(self):
        self.dirty = True
        for cb in self.listeners:
            cb()

    def _restore(self, st: _State):
        if st.data is not self._data:
            self.doc = pymupdf.open(stream=st.data, filetype="pdf")
            self._data = st.data
        self.overlays = clone_overlays(st.overlays)
        self._touch()

    def can_undo(self):
        return bool(self._undo)

    def can_redo(self):
        return bool(self._redo)

    def undo_label(self):
        return self._undo[-1].label if self._undo else ""

    def undo(self) -> bool:
        if not self._undo:
            return False
        st = self._undo.pop()
        self._redo.append(self._state(st.label))
        self._restore(st)
        return True

    def redo(self) -> bool:
        if not self._redo:
            return False
        st = self._redo.pop()
        self._undo.append(self._state(st.label))
        self._restore(st)
        return True

    # ------------------------------------------------------------- metin düzenleme
    def find_text(self, page_no: int, unrot_point) -> textedit.TextTarget:
        return textedit.find_target(self.doc[page_no], unrot_point, page_no)

    def font_options(self, target, new_text):
        return textedit.font_options(self.doc, self.doc[target.page_no], target, new_text)

    def preview_text_edit(self, plan: textedit.EditPlan):
        """Belgeye dokunmadan dener; (geçici belge, önizleme pixmap) döndürür."""
        return textedit.trial(self._data, plan)

    def apply_text_edit(self, plan: textedit.EditPlan):
        trial_doc, _ = textedit.trial(self._data, plan)  # güvenli değilse burada hata verir
        self._checkpoint("Metni düzenle")
        self.doc = trial_doc
        self._doc_changed()

    # ------------------------------------------------ Adobe benzeri paragraf düzenleme
    def paragraphs(self, page_no: int) -> list:
        key = (id(self._data), page_no)
        if getattr(self, "_para_key", None) != key:
            self._para_key = key
            self._para_cache = textblocks.find_paragraphs(self.doc[page_no], page_no)
        return self._para_cache

    def plan_paragraph(self, para, lines: list[str], style) -> "textblocks.ParaPlan":
        page = self.doc[para.page_no]
        return textblocks.make_plan(self.doc, page, para, lines, style, self.paragraphs(para.page_no))

    def apply_paragraph_edit(self, plan):
        new_doc, _ = textblocks.trial(self._data, plan)
        self._checkpoint("Metni düzenle")
        self.doc = new_doc
        self._doc_changed()

    # ------------------------------------------------------------------ eklemeler
    def add_overlay(self, page_no: int, ov: Overlay):
        self._checkpoint("Ekleme")
        self.overlays[page_no].append(ov)
        self._touch()
        return ov

    def find_overlay(self, oid: int):
        for p, lst in enumerate(self.overlays):
            for o in lst:
                if o.id == oid:
                    return p, o
        return None, None

    def update_overlay(self, oid: int, label="Düzenle", **changes):
        p, o = self.find_overlay(oid)
        if o is None:
            return
        self._checkpoint(label)
        # kopyayı değiştir (geri alma kayıtları paylaşmasın)
        import copy
        n = copy.copy(o)
        for k, v in changes.items():
            setattr(n, k, v)
        if isinstance(n, TextOverlay) and ({"text", "fontsize", "fontpath"} & changes.keys()):
            n.refit()
        idx = self.overlays[p].index(o)
        self.overlays[p][idx] = n
        self._touch()
        return n

    def remove_overlay(self, oid: int):
        p, o = self.find_overlay(oid)
        if o is None:
            return
        self._checkpoint("Sil")
        self.overlays[p] = [x for x in self.overlays[p] if x.id != oid]
        self._touch()

    def add_text(self, page_no: int, display_pt, text: str, fontsize=12.0, color=(0, 0, 0),
                 align=0, fontpath="") -> TextOverlay:
        """display_pt: ekranda görülen sayfa koordinatında metnin sol üst köşesi."""
        page = self.doc[page_no]
        ov = TextOverlay(cx=0, cy=0, w=0, h=0, rot=page.rotation, text=text, fontsize=fontsize,
                         color=color, align=align, fontpath=fontpath)
        ov.refit()
        cdisp = pymupdf.Point(display_pt) + (ov.w / 2, ov.h / 2)
        c = to_unrotated(page, cdisp)
        ov.cx, ov.cy = c.x, c.y
        return self.add_overlay(page_no, ov)

    def add_image(self, page_no: int, display_center, data: bytes, width_pt: float = 120.0,
                  name: str = "") -> ImageOverlay:
        pix = pymupdf.Pixmap(data)
        ratio = pix.height / pix.width if pix.width else 1
        page = self.doc[page_no]
        c = to_unrotated(page, display_center)
        ov = ImageOverlay(cx=c.x, cy=c.y, w=width_pt, h=width_pt * ratio, rot=page.rotation,
                          data=data, name=name)
        return self.add_overlay(page_no, ov)

    # --------------------------------------------------------- notlar / formlar
    def add_highlight(self, page_no: int, unrot_rect, color=(1, 1, 0)) -> bool:
        page = self.doc[page_no]
        r = pymupdf.Rect(unrot_rect)
        words = [pymupdf.Rect(w[:4]) for w in page.get_text("words") if pymupdf.Rect(w[:4]).intersects(r)]
        self._checkpoint("Vurgula")
        quads = [w.quad for w in words] if words else [r.quad]
        a = page.add_highlight_annot(quads)
        a.set_colors(stroke=color)
        a.update()
        self._doc_changed()
        return bool(words)

    def add_ink(self, page_no: int, unrot_points: list, color=(0, 0, 1), width=2.0):
        if len(unrot_points) < 2:
            return
        page = self.doc[page_no]
        self._checkpoint("Kalem")
        a = page.add_ink_annot([[tuple(p) for p in unrot_points]])
        a.set_colors(stroke=color)
        a.set_border(width=width)
        a.update()
        self._doc_changed()

    def widget_at(self, page_no: int, unrot_point):
        page = self.doc[page_no]
        pt = pymupdf.Point(unrot_point)
        for w in page.widgets() or []:
            if w.rect.contains(pt):
                return w
        return None

    def set_field(self, page_no: int, field_name: str, value):
        page = self.doc[page_no]
        self._checkpoint("Form")
        for w in page.widgets():
            if w.field_name == field_name:
                if w.field_type in (pymupdf.PDF_WIDGET_TYPE_CHECKBOX, pymupdf.PDF_WIDGET_TYPE_RADIOBUTTON):
                    w.field_value = w.on_state() if value else "Off"
                else:
                    w.field_value = value
                w.update()
                break
        self._doc_changed()

    # ------------------------------------------------------------- sayfa işlemleri
    def move_page(self, src: int, dst: int):
        """src indisindeki sayfayı dst indisine taşır (dst, taşımadan sonraki konum)."""
        if src == dst:
            return
        self._checkpoint("Sayfa taşı")
        order = list(range(self.page_count))
        p = order.pop(src)
        order.insert(dst, p)
        self._reorder(order)

    def reorder(self, order: list[int]):
        self._checkpoint("Sayfa sırala")
        self._reorder(order)

    def _reorder(self, order):
        self.doc.select(order)
        self.overlays = [self.overlays[i] for i in order]
        self._doc_changed()

    def rotate_pages(self, pages: list[int], delta: int):
        self._checkpoint("Döndür")
        for i in pages:
            pg = self.doc[i]
            pg.set_rotation((pg.rotation + delta) % 360)
        self._doc_changed()

    def delete_pages(self, pages: list[int]):
        pages = sorted(set(pages))
        if len(pages) >= self.page_count:
            raise ValueError("Belgedeki tüm sayfalar silinemez; en az bir sayfa kalmalı.")
        self._checkpoint("Sayfa sil")
        keep = [i for i in range(self.page_count) if i not in pages]
        self._reorder(keep)

    # --------------------------------------------------------------- çıktı/kayıt
    def flattened(self) -> pymupdf.Document:
        """Eklemeleri sayfaya işlenmiş yeni bir belge kopyası."""
        out = pymupdf.open(stream=self._data, filetype="pdf")
        for i, lst in enumerate(self.overlays):
            if not lst:
                continue
            page = out[i]
            for o in lst:
                o.flatten(page)
        return out

    def flattened_bytes(self) -> bytes:
        d = self.flattened()
        return d.tobytes(garbage=3, deflate=True)

    def suggested_name(self) -> str:
        if self.save_path:
            return self.save_path
        if self.source_path and os.path.exists(os.path.dirname(os.path.abspath(self.source_path))):
            p = Path(self.source_path)
            return str(p.with_name(p.stem + "_duzenlendi.pdf"))
        return str(Path.home() / "belge_duzenlendi.pdf")

    def save(self, path: str):
        safe_write(path, self.flattened_bytes(), self.page_count)
        self.save_path = path
        self.dirty = False
        for cb in self.listeners:
            cb()

    def export_pages(self, spec: str, path: str) -> list[int]:
        idx = parse_ranges(spec, self.page_count)
        d = self.flattened()
        d.select(idx)
        safe_write(path, d.tobytes(garbage=3, deflate=True), len(idx))
        return idx


def safe_write(path: str, data: bytes, expected_pages: int):
    """Önce geçici dosyaya yazar, yeniden açıp doğrular, sonra hedefin yerine koyar."""
    target = Path(path)
    folder = target.parent
    tmp = None
    try:
        fd, tmp = tempfile.mkstemp(prefix="." + target.stem + "_", suffix=".tmp", dir=str(folder))
        with os.fdopen(fd, "wb") as f:
            f.write(data)
            f.flush()
            os.fsync(f.fileno())
        chk = pymupdf.open(tmp)
        n = chk.page_count
        chk.close()
        if n != expected_pages:
            raise SaveError(f"Doğrulama başarısız: {n} sayfa okundu, {expected_pages} bekleniyordu.")
        os.replace(tmp, target)
        tmp = None
    except SaveError:
        raise
    except PermissionError:
        raise SaveError(f"“{folder}” klasörüne yazma izniniz yok ya da dosya başka bir programda açık.")
    except OSError as e:
        raise SaveError(f"Dosya kaydedilemedi: {e.strerror or e}")
    except Exception as e:
        raise SaveError(f"Kaydedilen dosya doğrulanamadı: {e}")
    finally:
        if tmp and os.path.exists(tmp):
            try:
                os.remove(tmp)
            except OSError:
                pass


def merge_files(paths: list[str]) -> bytes:
    out = pymupdf.open()
    for p in paths:
        src = open_pdf_bytes(p)
        out.insert_pdf(src)
    return out.tobytes(garbage=3, deflate=True)
