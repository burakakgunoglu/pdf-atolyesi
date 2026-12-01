# PDF Atölyesi

Windows 11 (64 bit) için Türkçe, tamamen çevrimdışı çalışan masaüstü PDF düzenleyicisi.
Belgeler yalnızca bu bilgisayarda işlenir; program internete bağlanmaz, hesap veya abonelik gerektirmez, filigran eklemez.

Kurulum ve EXE üretimi için: **KURULUM.md**

## Özellikler

| Alan | Ne yapar |
|---|---|
| Metni düzenle (Adobe benzeri) | Araç seçilince sayfadaki tüm yazılar kesik çizgili kutu olarak görünür. Kutuya tıklayınca yazı **sayfanın üzerinde, aynı yerde** düzenlenir. Üstte kayan biçim çubuğu vardır: yazı tipi, punto, **kalın**, *italik*, renk, sola/orta/sağa hizalama, “Sığdır”, “Tamam”, “Vazgeç”. Paragraflar satır satır yeniden akar; ekranda görünen satır kırılımları PDF'e aynen yazılır. Tablo hücreleri ayrı kutudur. Taşma ve alttaki yazıyla çakışma anında uyarılır. Enter yeni satır açar; Ctrl+Enter, “Tamam” ya da dışarı tıklamak kaydeder; Esc vazgeçer. Kayıt öncesinde değişiklik kopya belgede doğrulanır; güvenli değilse belgeye dokunulmaz ve neden Türkçe açıklanır. Döndürülmüş sayfalarda önizlemeli düzenleme penceresi açılır. |
| Metin ekle | Taranmış sayfaya plaka, tarih, adres yazma. Kaydedene kadar taşınabilir. Punto, renk, hizalama ve yazı tipi değiştirilebilir. Çift tıklayınca metin düzenlenir. |
| Kaşe / Görsel | Şeffaf PNG veya JPG ekleme. Sağ alt köşeden oran korunarak boyutlandırma. “Kaşelerim” kitaplığı `%APPDATA%\PDFAtolyesi\kaseler` klasöründedir. |
| Vurgula, Kalem | Standart PDF notları (Highlight, Ink) olarak kaydedilir; diğer okuyucularda da görünür. |
| Formlar | Metin alanı, onay kutusu, seçim listesi doldurma. Değerler PDF form alanına yazılır ve görünüm akışı üretilir. |
| Sayfalar | Küçük resimden sürükleyerek sıralama, 90° sağa/sola döndürme, silme, birleştirme (sıra seçilerek), “Sayfaları ayır” (`1,3-5`). |
| Görünüm | Yakınlaştırma (Ctrl+tekerlek, Ctrl+/−), genişliğe sığdırma (Ctrl+0), metin arama (Ctrl+F, Enter ile sonraki). |
| Yazdırma | Windows yazdırma penceresi (Ctrl+P) ve baskı önizleme. Yatay veya döndürülmüş sayfalar yönüne göre basılır. |
| Kayıt | İlk kayıtta `dosyaadı_duzenlendi.pdf` önerilir. Üzerine yazmadan önce onay istenir. Önce geçici dosyaya yazılır, yeniden açılarak doğrulanır, sonra hedefin yerine konur. Hata olursa düzenlemeler ekranda kalır ve başka konuma kaydetme önerilir. |
| Geri alma | Ctrl+Z / Ctrl+Y (metin, kaşe, not, form, sayfa işlemlerinin tümü). Son 40 adım tutulur. |
| Çıkış | Kaydedilmemiş değişiklik varsa “Kaydet / Kaydetmeden çık / Vazgeç” sorulur. |

İkinci sürüme ayrılanlar: Türkçe/İngilizce OCR (taranmış belgeyi aranabilir hâle getirme).

## PDF motorunun seçimi (yapılan deneme)

Seçim, istenen örnek üzerinde yapılan denemeyle yapıldı. Örnek, gömülü ve alt kümeli Liberation Sans fontu, kenarlıklı ve açık mavi zeminli hücreleri olan bir teklif tablosuydu. Bu tabloda `1.250 EUR` değeri `1.450 EUR` yapıldı.

* **PyMuPDF (MuPDF) seçildi.** Hedef satırın glifleri, çizgilere ve görsellere dokunmayan bir redaksiyonla (`PDF_REDACT_LINE_ART_NONE`, `PDF_REDACT_IMAGE_NONE`, zemin dolgusu yok) içerik akışından gerçekten silinir. Yeni metin aynı taban çizgisine yazılır. Sonuç şöyle oldu:
  * Kaydedilen dosyada eski tutar 0 kez, yeni tutar 1 kez bulundu (MuPDF ve Poppler/pdftotext ile).
  * Önce/sonra görüntü farkı yalnızca tutarın piksellerindeydi. Çizgiler, mavi zemin ve yandaki açıklama aynen kaldı.
* pypdf, pikepdf ve pypdfium2 içerik akışını okuyabiliyor, ancak tek bir satırın gliflerini güvenle kaldırıp aynı yere yazacak bir metin düzenleme katmanı sunmuyor. Bunun için sıfırdan bir içerik akışı ayrıştırıcısı yazmak gerekirdi.
* **Özgün yazı tipi:** Denemede gömülü font alt kümeli çıktı ve Unicode eşlemesi yoktu. Çoğu PDF'de durum böyledir, bu yüzden aynı fontla yeni rakam yazılamaz. Program sırayla şunları dener:
  1. Fontun tamamı gömülüyse ve tüm karakterleri içeriyorsa özgün yazı tipi.
  2. Aynı aileden Windows fontu (ör. Helvetica/Arial için Arial).
  3. Programla gelen Liberation veya DejaVu fontu.

  Türkçe karakter eksikse bunu açıklar ve alternatif listeler.
* **Güvenlik kontrolü:** Değişiklik önce bellekteki bir kopyada uygulanır. Kopya yeniden açılır ve iki şey denetlenir: başka bir metin kayboldu mu, yeni metin geri okunabiliyor mu? Sorun varsa asıl belgeye dokunulmaz ve neden Türkçe açıklanır. Taranmış sayfa, dikey veya eğik metin, Type3 font ve görünmez OCR katmanı gibi durumlar da baştan reddedilir.

## Kullanılan kütüphaneler, sürümler ve lisanslar

| Bileşen | Sürüm | Lisans | Dağıtım koşulu |
|---|---|---|---|
| PyMuPDF (MuPDF) | 2.2 | **GNU AGPL 3.0** veya Artifex ticari lisansı | Programı başkalarına dağıtırsanız (EXE dahil) tüm kaynak kodu AGPL ile birlikte sunmanız gerekir. Bu paket kaynak kodu zaten içerir. Kapalı kaynak dağıtmak veya ürün olarak satmak için Artifex'ten ticari lisans gerekir. Şirket içinde kullanım ücretsizdir; AGPL'in kaynak paylaşma şartı yalnızca dağıtımda ve ağ üzerinden hizmet sunulduğunda doğar. |
| PySide6-Essentials / shiboken6 (Qt 6) | 6.12.1 | LGPL 3.0 (veya GPL 2/3) | Qt DLL'leri ayrı dosyalar olarak (`_internal` klasörü) dağıtılır ve kullanıcı bunları değiştirebilir. Bu, PyInstaller'ın “klasör” (onedir) modunda sağlanır. Lisans metni ve Qt kaynağına erişim bilgisi verilmelidir: https://www.qt.io/licensing |
| PyInstaller | 6.22.3 | GPL 2 + bootloader istisnası | Üretilen EXE'yi istediğiniz lisansla dağıtabilirsiniz. |
| Liberation Sans/Serif/Mono fontları (normal, kalın, italik, kalın italik) | 2.1 | SIL Open Font License 1.1 | Programla birlikte dağıtılabilir (`pdf_atolyesi/fonts/LICENSE-Liberation.txt`). |
| DejaVu Sans fontu | 2.37 | Bitstream Vera / serbest lisans | Programla birlikte dağıtılabilir (`pdf_atolyesi/fonts/LICENSE-DejaVu.txt`). |
| Yalnızca test: pytest 9.1.1, Pillow 13.0.0, reportlab 5.0.1, pypdf 6.17.0 | | MIT/BSD/HPND | EXE'ye girmez. |

Özet: Şirket içinde kullanım tamamen ücretsizdir; filigran ve abonelik yoktur. EXE'yi şirket dışına (müşteriye, başka firmaya) verecekseniz kaynak kodu da birlikte vermeniz yeterlidir (AGPL). Kapalı kaynak satış ise ticari MuPDF lisansı gerektirir.

## Proje yapısı

```
main.py                       PyInstaller giriş dosyası
pdf_atolyesi/
  app.py                      QApplication, Türkçe Qt çevirileri, hata yakalama
  core/                       Arayüzden bağımsız motor (test edilir)
    document.py               belge modeli, geri al/yinele, sayfa işlemleri, güvenli kayıt, birleştir/ayır
    textblocks.py             yazıları paragraf kutularına ayırma, çok satırlı düzenleme, biçim/font çözümü
    textedit.py               tek satır düzenleme (döndürülmüş sayfa penceresi), sığma hesabı
    overlays.py               taşınabilir metin ve görsel eklemeleri, sayfaya işleme
    fonts.py                  yazı tipi seçimi ve Türkçe karakter kontrolü
    geometry.py               döndürülmüş sayfa koordinat dönüşümleri
    stamps.py                 kaşe kitaplığı
  ui/                         PySide6 arayüzü (ana pencere, sayfa görünümü, yerinde düzenleyici, diyaloglar, yazdırma)
  fonts/                      programla gelen fontlar ve lisansları
tests/
  fixtures.py                 örnek teklif, döndürülmüş taranmış CMR, form, A/B PDF'leri, kaşe üretir
  test_kabul.py               kabul testleri (motor)
  test_arayuz.py              arayüz testleri (gerçek fare/klavye olaylarıyla)
  test_paragraf.py            paragraf düzenleme (motor)
  test_yerinde.py             sayfada yerinde düzenleme ve biçim çubuğu (arayüz)
build.ps1                     Windows paketini üretir
requirements.txt              çalışma zamanı bağımlılıkları (sabit sürüm)
requirements-dev.txt          paketleme + test bağımlılıkları
```

Teknik not: Eklenen metin ve kaşeler, kaydedilene kadar sayfanın döndürülmemiş koordinatlarında ayrı nesneler olarak tutulur. Bu sayede taşınabilir ve geri alınabilirler. Kayıt, yazdırma ve “Sayfaları ayır” sırasında bir kopyaya işlenirler. Sayfa daha sonra döndürülürse kaşe sayfayla birlikte döner. Geri alma, her adımda belgenin bellek görüntüsünü saklayarak çalışır.

## Testler

```
python -m pytest -v tests        # Windows'ta: set QT_QPA_PLATFORM=offscreen  (isteğe bağlı)
python tests\fixtures.py ornekler  # elle denemek için örnek PDF'leri üretir
```

## Bilinen sınırlamalar (metin düzenleme)
* Bir paragrafın tamamına tek biçim uygulanır. Paragrafın içindeki tek bir kelimeyi ayrı kalın/renkli yapmak sonraki sürümdedir.
* İki yana yaslı paragraflar düzenlenince sola hizalı yazılır.
* Belgeye yalnızca kullanılan harfleriyle gömülmüş fontlarda (çoğu PDF böyledir) yeni metin, aynı ailenin eşdeğeriyle yazılır. Örneğin Arial/Helvetica için ölçüleri birebir aynı olan Liberation Sans kullanılır.
