"""Yazdırma: eklemeler işlenmiş belgeyi, ekrandaki yerleşimle aynı biçimde yazıcıya çizer."""
from __future__ import annotations

import pymupdf
from PySide6.QtCore import QRectF, Qt
from PySide6.QtGui import QImage, QPageLayout, QPainter


def paint_document(printer, flat: pymupdf.Document, pages: list[int] | None = None, dpi: int = 300):
    pages = list(range(flat.page_count)) if pages is None else pages
    painter = QPainter()
    first = True
    for i in pages:
        page = flat[i]
        landscape = page.rect.width > page.rect.height
        printer.setPageOrientation(QPageLayout.Landscape if landscape else QPageLayout.Portrait)
        if first:
            if not painter.begin(printer):
                raise RuntimeError("Yazıcı başlatılamadı.")
            first = False
        else:
            printer.newPage()
        res = min(dpi, max(150, printer.resolution()))
        pm = page.get_pixmap(dpi=res, annots=True)
        img = QImage(pm.samples, pm.width, pm.height, pm.stride, QImage.Format_RGB888)
        target = QRectF(painter.viewport())
        s = min(target.width() / img.width(), target.height() / img.height())
        w, h = img.width() * s, img.height() * s
        painter.setRenderHint(QPainter.SmoothPixmapTransform)
        painter.drawImage(QRectF((target.width() - w) / 2, (target.height() - h) / 2, w, h), img)
    if not first:
        painter.end()
