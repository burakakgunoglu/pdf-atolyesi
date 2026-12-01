"""Yazı tipi seçimi: özgün font -> aynı aileden sistem fontu -> paketle gelen font."""
from __future__ import annotations

import os
import re
import sys
from dataclasses import dataclass
from pathlib import Path
from functools import lru_cache

import pymupdf


def resource_dir() -> Path:
    """PyInstaller paketinde ve kaynak koddan çalışırken kaynak klasörü."""
    base = getattr(sys, "_MEIPASS", None)
    if base:
        return Path(base) / "pdf_atolyesi"
    return Path(__file__).resolve().parent.parent


BUNDLED_DIR = resource_dir() / "fonts"

# Paketle gelen fontlar (her bilgisayarda bulunur)
BUNDLED = {
    ("sans", False, False): "LiberationSans-Regular.ttf",
    ("sans", True, False): "LiberationSans-Bold.ttf",
    ("sans", False, True): "LiberationSans-Italic.ttf",
    ("sans", True, True): "LiberationSans-BoldItalic.ttf",
    ("serif", False, False): "LiberationSerif-Regular.ttf",
    ("serif", True, False): "LiberationSerif-Bold.ttf",
    ("serif", False, True): "LiberationSerif-Italic.ttf",
    ("serif", True, True): "LiberationSerif-BoldItalic.ttf",
    ("mono", False, False): "LiberationMono-Regular.ttf",
    ("mono", True, False): "LiberationMono-Bold.ttf",
    ("mono", False, True): "LiberationMono-Italic.ttf",
    ("mono", True, True): "LiberationMono-BoldItalic.ttf",
    ("dejavu", False, False): "DejaVuSans.ttf",
    ("dejavu", True, False): "DejaVuSans-Bold.ttf",
}

# PDF'deki font adı -> Windows font dosyaları (normal, kalın, italik, kalın italik)
WINDOWS_FAMILIES = {
    "arial": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans"),
    "helvetica": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans"),
    "liberationsans": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans"),
    "arimo": ("arial.ttf", "arialbd.ttf", "ariali.ttf", "arialbi.ttf", "sans"),
    "times": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "serif"),
    "timesnewroman": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "serif"),
    "liberationserif": ("times.ttf", "timesbd.ttf", "timesi.ttf", "timesbi.ttf", "serif"),
    "courier": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf", "mono"),
    "couriernew": ("cour.ttf", "courbd.ttf", "couri.ttf", "courbi.ttf", "mono"),
    "calibri": ("calibri.ttf", "calibrib.ttf", "calibrii.ttf", "calibriz.ttf", "sans"),
    "cambria": ("cambria.ttc", "cambriab.ttf", "cambriai.ttf", "cambriaz.ttf", "serif"),
    "verdana": ("verdana.ttf", "verdanab.ttf", "verdanai.ttf", "verdanaz.ttf", "sans"),
    "tahoma": ("tahoma.ttf", "tahomabd.ttf", "tahoma.ttf", "tahomabd.ttf", "sans"),
    "segoeui": ("segoeui.ttf", "segoeuib.ttf", "segoeuii.ttf", "segoeuiz.ttf", "sans"),
    "georgia": ("georgia.ttf", "georgiab.ttf", "georgiai.ttf", "georgiaz.ttf", "serif"),
    "trebuchetms": ("trebuc.ttf", "trebucbd.ttf", "trebucit.ttf", "trebucbi.ttf", "sans"),
    "dejavusans": ("DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "DejaVuSans.ttf", "DejaVuSans-Bold.ttf", "dejavu"),
}


def font_dirs() -> list[Path]:
    dirs = []
    windir = os.environ.get("WINDIR")
    if windir:
        dirs.append(Path(windir) / "Fonts")
    local = os.environ.get("LOCALAPPDATA")
    if local:
        dirs.append(Path(local) / "Microsoft" / "Windows" / "Fonts")
    dirs += [Path("/usr/share/fonts/truetype/msttcorefonts")]
    return [d for d in dirs if d.is_dir()]


@dataclass
class FontChoice:
    label: str            # kullanıcıya gösterilen ad
    path: str | None      # TTF yolu (None => buffer)
    buffer: bytes | None = None
    note: str = ""

    def font(self) -> pymupdf.Font:
        return _load_font(self.path, self.buffer)

    @property
    def key(self) -> str:
        if self.path:
            return "F" + str(abs(hash(self.path)) % 10**8)
        return "F" + str(abs(hash(self.buffer)) % 10**8)


@lru_cache(maxsize=64)
def _load_font_path(path: str) -> pymupdf.Font:
    return pymupdf.Font(fontfile=path)


def _load_font(path, buffer):
    if path:
        return _load_font_path(path)
    return pymupdf.Font(fontbuffer=buffer)


_ROUNDTRIP = "1.450 EUR Iğdır Şişli Çeşme Gümüş"
_rt_cache: dict = {}


def roundtrips(path: str | None, buffer: bytes | None = None) -> bool:
    """Bu fontla yazılan metin PDF'ten birebir geri okunuyor mu?

    Örn. Windows'taki Arial/Calibri/Times ile yazılan boşluk U+00A0 olarak
    okunur; o zaman diğer okuyucularda arama bozulur. Böyle fontlar elenir."""
    key = path or hash(buffer)
    if key not in _rt_cache:
        ok = False
        try:
            d = pymupdf.open()
            p = d.new_page()
            if path:
                p.insert_font(fontname="RT", fontfile=path)
            else:
                p.insert_font(fontname="RT", fontbuffer=buffer)
            p.insert_text((50, 100), _ROUNDTRIP, fontname="RT", fontsize=12)
            d2 = pymupdf.open(stream=d.tobytes(), filetype="pdf")
            ok = d2[0].get_text().strip() == _ROUNDTRIP
        except Exception:
            ok = False
        _rt_cache[key] = ok
    return _rt_cache[key]


def covers(font: pymupdf.Font, text: str) -> list[str]:
    """Fontta bulunmayan karakterleri döndürür."""
    missing = []
    for ch in text:
        if ch.isspace():
            continue
        if not font.has_glyph(ord(ch)):
            missing.append(ch)
    return sorted(set(missing))


def normalize_family(name: str) -> tuple[str, bool, bool]:
    """'ABCDEF+Arial-BoldMT' -> ('arial', bold, italic)."""
    n = name.split("+", 1)[-1]
    low = n.lower()
    bold = bool(re.search(r"bold|black|heavy|semibold|demi", low))
    italic = bool(re.search(r"italic|oblique", low))
    base = re.split(r"[-,]", n)[0]
    base = re.sub(r"(MT|PS|PSMT)$", "", base)
    base = re.sub(r"[^a-z]", "", base.lower())
    base = re.sub(r"(bold|italic|oblique|regular)+$", "", base)
    return base, bold, italic


def bundled_choice(kind: str, bold: bool, italic: bool) -> FontChoice:
    for key in ((kind, bold, italic), (kind, bold, False), (kind, False, False), ("sans", False, False)):
        if key in BUNDLED:
            f = BUNDLED_DIR / BUNDLED[key]
            if f.exists():
                return FontChoice(label=f"{f.stem} (programla gelen)", path=str(f))
    raise FileNotFoundError("Programla gelen yazı tipleri bulunamadı: " + str(BUNDLED_DIR))


def all_bundled() -> list[FontChoice]:
    out = []
    for fname in sorted(set(BUNDLED.values())):
        f = BUNDLED_DIR / fname
        if f.exists():
            out.append(FontChoice(label=f"{f.stem} (programla gelen)", path=str(f)))
    return out


def candidates_for(doc: pymupdf.Document, span_font: str, flags: int, page: pymupdf.Page,
                   text: str) -> tuple[list[FontChoice], str]:
    """Yeni metin için uygun yazı tipi adaylarını sırayla döndürür.

    İkinci değer kullanıcıya gösterilecek açıklamadır (özgün font neden kullanılamadı vb.).
    """
    fam, bold, italic = normalize_family(span_font)
    bold = bold or bool(flags & 16)
    italic = italic or bool(flags & 2)
    notes = []
    result: list[FontChoice] = []

    # 1) Özgün gömülü font (alt küme değilse ve tüm karakterleri içeriyorsa)
    orig = None
    for xref, ext, ftype, basefont, *_ in page.get_fonts(full=True):
        if basefont.split("+", 1)[-1] == span_font.split("+", 1)[-1] or basefont == span_font:
            orig = (xref, ext, basefont)
            break
    if orig and orig[1] in ("ttf", "otf", "cff", "pfa", "pfb", "cid"):
        try:
            name, ext, _t, buf = doc.extract_font(orig[0])
            if buf:
                f = pymupdf.Font(fontbuffer=buf)
                miss = covers(f, text)
                if not miss and roundtrips(None, buf):
                    result.append(FontChoice(label=f"{span_font} (özgün yazı tipi)", path=None, buffer=buf))
                elif not miss:
                    notes.append(f"Özgün yazı tipi ({span_font}) ile yazılan metin diğer okuyucularda "
                                 f"doğru aranamıyor; yerine eşdeğer yazı tipi kullanılacak.")
                elif "+" in orig[2]:
                    notes.append(f"Özgün yazı tipi ({span_font}) belgeye yalnızca kullanılan harflerle "
                                 f"gömülmüş; yeni metindeki bazı karakterleri içermiyor.")
                else:
                    notes.append(f"Özgün yazı tipi ({span_font}) şu karakterleri içermiyor: {' '.join(miss)}")
        except Exception:
            notes.append(f"Özgün yazı tipi ({span_font}) belgeden okunamadı.")
    elif orig and orig[1] == "n/a":
        notes.append(f"Özgün yazı tipi ({span_font}) belgeye gömülmemiş.")

    # 2) Aynı aileden sistem fontu
    kind = "sans"
    if fam in WINDOWS_FAMILIES:
        files = WINDOWS_FAMILIES[fam]
        kind = files[4]
        idx = (1 if bold else 0) + (2 if italic else 0)
        for d in font_dirs():
            p = d / files[idx]
            if p.exists():
                try:
                    f = _load_font_path(str(p))
                    if not covers(f, text) and roundtrips(str(p)):
                        result.append(FontChoice(label=f"{p.stem} (sistem yazı tipi, aynı aile)", path=str(p)))
                        break
                except Exception:
                    pass
    elif any(k in fam for k in ("times", "serif", "roman", "garamond", "georgia", "cambria")):
        kind = "serif"
    elif any(k in fam for k in ("courier", "mono", "consol")):
        kind = "mono"

    # 3) Programla gelen benzer font
    bc = bundled_choice(kind, bold, italic)
    if not covers(bc.font(), text):
        result.append(bc)
    dv = bundled_choice("dejavu", bold, False)
    if not covers(dv.font(), text) and dv.path != bc.path:
        result.append(dv)
    # diğer paket fontları (kullanıcı seçebilsin)
    for c in all_bundled():
        if c.path not in {r.path for r in result} and not covers(c.font(), text):
            result.append(c)
    return result, " ".join(notes)


def default_text_font() -> FontChoice:
    return bundled_choice("sans", False, False)
