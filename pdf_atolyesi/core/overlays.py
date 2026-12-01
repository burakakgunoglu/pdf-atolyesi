"""Kaydedilene kadar taşınabilen eklemeler: metin kutuları ve görseller (kaşe/imza)."""
from __future__ import annotations

import itertools
from dataclasses import dataclass, field

import pymupdf

from .fonts import FontChoice, default_text_font, _load_font_path

_ids = itertools.count(1)


@dataclass
class Overlay:
    """Geometri: içeriğin dik durduğu çerçevenin genişliği/yüksekliği (w, h)
    ve merkezinin döndürülmemiş sayfa koordinatları (cx, cy).
    rot: eklendiği andaki sayfa dönüşü; içerik bu dönüşte ekranda dik görünür."""
    cx: float
    cy: float
    w: float
    h: float
    rot: int = 0
    id: int = field(default_factory=lambda: next(_ids))

    def unrotated_rect(self) -> pymupdf.Rect:
        if self.rot % 180 == 0:
            hw, hh = self.w / 2, self.h / 2
        else:
            hw, hh = self.h / 2, self.w / 2
        return pymupdf.Rect(self.cx - hw, self.cy - hh, self.cx + hw, self.cy + hh)


@dataclass
class TextOverlay(Overlay):
    text: str = ""
    fontsize: float = 12.0
    color: tuple = (0.0, 0.0, 0.0)
    align: int = 0          # 0 sol, 1 orta, 2 sağ
    fontpath: str = ""

    LINE = 1.25

    def font(self) -> pymupdf.Font:
        if not self.fontpath:
            self.fontpath = default_text_font().path
        return _load_font_path(self.fontpath)

    def refit(self):
        """Metin/punto değişince çerçeveyi yeniden hesapla (merkez sabit)."""
        f = self.font()
        lines = self.text.split("\n") or [""]
        width = max((f.text_length(l, self.fontsize) for l in lines), default=0)
        self.w = max(width, self.fontsize) + 4
        self.h = len(lines) * self.fontsize * self.LINE + 2

    def flatten(self, page: pymupdf.Page):
        f = self.font()
        fname = "PA" + str(abs(hash(self.fontpath)) % 10**7)
        page.insert_font(fontname=fname, fontfile=self.fontpath)
        r = self.unrotated_rect()
        # insert_textbox sığmazsa hiç yazmaz; bu yüzden kutuyu dikeyde biraz büyüt
        big = pymupdf.Rect(r)
        if self.rot % 180 == 0:
            if self.rot == 0:
                big.y1 += self.fontsize
            else:
                big.y0 -= self.fontsize
        else:
            if self.rot == 90:
                big.x1 += self.fontsize
            else:
                big.x0 -= self.fontsize
        rc = page.insert_textbox(big, self.text, fontname=fname, fontsize=self.fontsize,
                                 color=self.color, align=self.align, rotate=self.rot,
                                 lineheight=self.LINE)
        if rc < 0:
            raise RuntimeError("Metin kutusu sayfaya yazılamadı (alan yetersiz).")


@dataclass
class ImageOverlay(Overlay):
    data: bytes = b""
    name: str = ""

    def flatten(self, page: pymupdf.Page):
        page.insert_image(self.unrotated_rect(), stream=self.data, rotate=self.rot,
                          keep_proportion=False, overlay=True)


def clone_overlays(pages: list[list[Overlay]]) -> list[list[Overlay]]:
    import copy
    return [[copy.copy(o) for o in lst] for lst in pages]
