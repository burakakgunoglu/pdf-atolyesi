"""Sık kullanılan kaşe/imza görsellerini cihazda saklar (%APPDATA%\\PDFAtolyesi\\kaseler)."""
from __future__ import annotations

import os
import re
from pathlib import Path


def library_dir() -> Path:
    base = os.environ.get("APPDATA") or os.path.join(Path.home(), ".config")
    d = Path(base) / "PDFAtolyesi" / "kaseler"
    d.mkdir(parents=True, exist_ok=True)
    return d


def list_stamps(folder: Path | None = None) -> list[Path]:
    folder = folder or library_dir()
    return sorted([p for p in folder.iterdir() if p.suffix.lower() in (".png", ".jpg", ".jpeg")],
                  key=lambda p: p.name.lower())


def save_stamp(data: bytes, name: str, folder: Path | None = None) -> Path:
    folder = folder or library_dir()
    for existing in list_stamps(folder):        # aynı görsel zaten kayıtlıysa yeniden kaydetme
        if existing.read_bytes() == data:
            return existing
    stem = re.sub(r"[^\w\- ]", "_", Path(name).stem).strip() or "kase"
    ext = Path(name).suffix.lower() if Path(name).suffix.lower() in (".png", ".jpg", ".jpeg") else ".png"
    p = folder / (stem + ext)
    i = 2
    while p.exists():
        p = folder / f"{stem}_{i}{ext}"
        i += 1
    p.write_bytes(data)
    return p


def delete_stamp(path: Path):
    Path(path).unlink(missing_ok=True)
