"""CI teşhis: Windows fontlarıyla eklenen metin geri okunabiliyor mu?"""
import os, sys
from pathlib import Path
import pymupdf
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from pdf_atolyesi.core.fonts import BUNDLED_DIR
fonts = [str(BUNDLED_DIR / "LiberationSans-Regular.ttf")]
w = os.environ.get("WINDIR")
if w:
    fonts += [os.path.join(w, "Fonts", f) for f in ("arial.ttf", "calibri.ttf", "times.ttf")]
for f in fonts:
    if not os.path.exists(f):
        print("YOK", f); continue
    d = pymupdf.open(); p = d.new_page()
    p.insert_font(fontname="FX", fontfile=f)
    p.insert_text((72, 100), "1.450 EUR Iğdır Şişli", fontname="FX", fontsize=12)
    d2 = pymupdf.open(stream=d.tobytes(), filetype="pdf")
    fnt = pymupdf.Font(fontfile=f)
    print(os.path.basename(f), "glif:", fnt.has_glyph(ord("4")), "fonts:", d2[0].get_fonts(), "->", repr(d2[0].get_text()))
