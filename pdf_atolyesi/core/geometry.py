"""Döndürülmüş sayfalarda koordinat dönüşümleri.

Tüm kalıcı veriler (eklenen metin, kaşe, not) sayfanın DÖNDÜRÜLMEMİŞ koordinatlarında
saklanır. Ekranda gösterilen koordinatlar sayfanın mevcut dönüşüne göre hesaplanır.
"""
from __future__ import annotations

import pymupdf


def unrotated_size(page: pymupdf.Page) -> tuple[float, float]:
    cb = page.cropbox
    return cb.width, cb.height


def rot_matrix(w: float, h: float, rot: int) -> pymupdf.Matrix:
    """Döndürülmemiş (w x h) sayfa koordinatlarını `rot` derece döndürülmüş görünüme çevirir."""
    rot %= 360
    if rot == 0:
        return pymupdf.Matrix(1, 0, 0, 1, 0, 0)
    if rot == 90:
        return pymupdf.Matrix(0, 1, -1, 0, h, 0)
    if rot == 180:
        return pymupdf.Matrix(-1, 0, 0, -1, w, h)
    if rot == 270:
        return pymupdf.Matrix(0, -1, 1, 0, 0, w)
    raise ValueError("Sayfa dönüşü 90'ın katı olmalı")


def to_display(page: pymupdf.Page, pt) -> pymupdf.Point:
    w, h = unrotated_size(page)
    return pymupdf.Point(pt) * rot_matrix(w, h, page.rotation)


def to_unrotated(page: pymupdf.Page, pt) -> pymupdf.Point:
    w, h = unrotated_size(page)
    return pymupdf.Point(pt) * ~rot_matrix(w, h, page.rotation)


def rect_to_display(page, rect) -> pymupdf.Rect:
    w, h = unrotated_size(page)
    return (pymupdf.Rect(rect) * rot_matrix(w, h, page.rotation)).normalize()


def rect_to_unrotated(page, rect) -> pymupdf.Rect:
    w, h = unrotated_size(page)
    return (pymupdf.Rect(rect) * ~rot_matrix(w, h, page.rotation)).normalize()
