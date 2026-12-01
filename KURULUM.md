# PDF Atölyesi — Kurulum Rehberi (Windows 11, 64 bit)

`PDFAtolyesi.exe` bir kez, sizin bilgisayarınızda üretilir (yaklaşık 10 dakika). Sonra oluşan klasör, Python kurulu olmayan her Windows 11 bilgisayara kopyalanıp çift tıklanarak çalıştırılabilir.

## A. EXE'yi üretmek (bir kez)

### 1. Python'u kurun
1. https://www.python.org/downloads/windows/ adresinden **Python 3.13 – Windows installer (64-bit)** dosyasını indirin.
2. Kurulumun ilk ekranında alttaki **“Add python.exe to PATH”** kutusunu işaretleyin, sonra **Install Now**'a tıklayın.
3. Kontrol: Başlat menüsünde “PowerShell” yazıp açın ve şunu yazın:
   ```
   py --version
   ```
   `Python 3.13.x` görmelisiniz.

> Paketleme sırasında bağımlılıklar internetten indirilir: PyMuPDF, PySide6, PyInstaller. Program **çalışırken** internet kullanmaz.

### 2. Proje klasörünü hazırlayın
1. `PDF_Atolyesi.zip` dosyasına sağ tıklayıp **Tümünü ayıkla…** deyin. Örnek hedef: `C:\PDF_Atolyesi`
2. Klasörün içinde `build.ps1`, `main.py`, `pdf_atolyesi` ve `tests` öğelerini görmelisiniz.

### 3. Paketi üretin
1. Dosya Gezgini'nde `C:\PDF_Atolyesi` klasörünü açın.
2. Adres çubuğuna `powershell` yazıp Enter'a basın. PowerShell bu klasörde açılır.
3. Şu komutu çalıştırın:
   ```
   powershell -ExecutionPolicy Bypass -File .\build.ps1
   ```
   Betik sırasıyla şunları yapar:
   - Python'u bulur.
   - `.venv` sanal ortamını kurar.
   - Bağımlılıkları sabit sürümlerle yükler.
   - **Kabul testlerini çalıştırır.** Testler başarısızsa paket üretmez.
   - PyInstaller ile paketler.

   Testleri atlamak için: `powershell -ExecutionPolicy Bypass -File .\build.ps1 -TestleriAtla`
4. Sonunda yeşil renkte **TAMAM** yazısı çıkar.

### 4. EXE nerede?
```
C:\PDF_Atolyesi\dist\PDFAtolyesi\PDFAtolyesi.exe      ← çift tıklayın
C:\PDF_Atolyesi\dist\PDFAtolyesi\_internal\           ← gerekli yan dosyalar (silmeyin)
C:\PDF_Atolyesi\dist\PDFAtolyesi_Windows.zip          ← başka bilgisayarlara dağıtmak için
```
`PDFAtolyesi.exe` tek başına taşınmaz; **`dist\PDFAtolyesi` klasörünün tamamı** birlikte taşınmalıdır.

## B. Kullanıcı bilgisayarına kurulum (Python gerekmez)
1. `PDFAtolyesi_Windows.zip` dosyasını ayıklayın. Örnek hedef: `C:\Program Files\PDFAtolyesi` ya da `Belgeler\PDFAtolyesi`
2. `PDFAtolyesi.exe` dosyasına sağ tıklayın, **Daha fazla seçenek göster → Gönder → Masaüstü (kısayol oluştur)** yolunu izleyin.
3. İlk açılışta Windows SmartScreen **“Windows bilgisayarınızı korudu”** derse **Ek bilgi → Yine de çalıştır**'a tıklayın. Program imzasız olduğu için bu uyarı normaldir.
4. İsterseniz PDF'lere sağ tıklayıp **Birlikte aç → Başka uygulama seç** ile PDF Atölyesi'ni seçebilirsiniz.

## C. Sorun giderme
| Belirti | Çözüm |
|---|---|
| `py` tanınmıyor | Python kurulumunda “Add to PATH” işaretlenmemiş. Python'u yeniden kurun ya da `python` komutunu deneyin. |
| “betik çalıştırma devre dışı” hatası | Komutu tam olarak `powershell -ExecutionPolicy Bypass -File .\build.ps1` biçiminde yazın. |
| `pip install` hatası | İnternet veya şirket proxy'si engelliyor olabilir. Proxy için: `set HTTPS_PROXY=http://proxy:port` |
| Antivirüs EXE'yi karantinaya alıyor | PyInstaller ile üretilen imzasız programlarda olabilir. `dist\PDFAtolyesi` klasörünü istisnaya ekleyin. |
| Türkçe karakterler bozuk görünüyor (build çıktısında) | Yalnızca konsol görünümüdür, programı etkilemez. |

## D. Windows'ta elle kontrol edilmesi gerekenler
Bu adımlar test sunucusunda otomatik denenemedi, çünkü gerçek Windows ekranı ve yazıcı gerektiriyor:
1. EXE'nin çift tıklamayla açılması ve PDF'in pencereye **sürükle-bırak** ile açılması.
2. `teklif.pdf` üzerinde **Metni düzenle** aracıyla `1.250 EUR` değerine çift tıklayıp `1.450 EUR` yazın. Önizlemeyi kontrol edip kaydedin. Dosyayı Edge/Acrobat'ta açın, Ctrl+F ile `1.250` arayın (0 sonuç çıkmalı). `1.450 EUR` yazısını seçip kopyalayın.
3. Döndürülmüş CMR'de %150 yakınlaştırmayla `34 ABC 123` yazısı ve şeffaf kaşe ekleyin. **Baskı önizleme** ile Windows **Yazdır** penceresinde (Ctrl+P) konumları karşılaştırın. Gerçek yazıcıdan ya da “Microsoft Print to PDF” ile çıktı alın.
4. Formda `Iğdır, Şişli, Çeşme` yazıp onay kutusunu işaretleyin. Edge ve Acrobat Reader'da açıp görünümü kontrol edin.
5. Küçük resimleri **fareyle sürükleyerek** sıralayın. Ctrl+Z ve Ctrl+Y ile geri alın ve yineleyin.
6. Yazma izni olmayan bir konuma kaydetmeyi deneyin (ör. `C:\Windows`). Hata mesajından sonra “Başka konuma kaydet” yolunu izleyin.
7. Kaşe kitaplığı: “Bu görseli kaşelerime kaydet” işaretliyken bir PNG ekleyin. Programı kapatıp açın; kaşe listede durmalı (`%APPDATA%\PDFAtolyesi\kaseler`).
8. Programı kaydetmeden kapatın. **Kaydet / Kaydetmeden çık / Vazgeç** sorusu gelmeli.

## E. Geliştiriciler için (Python ile doğrudan çalıştırma)
```
cd C:\PDF_Atolyesi
py -3.13 -m venv .venv
.venv\Scripts\activate
pip install -r requirements-dev.txt
python main.py                 # programı açar
python -m pytest -v tests      # testler
python tests\fixtures.py ornekler   # deneme PDF'leri: ornekler\teklif.pdf, cmr_taranmis.pdf, form.pdf, A.pdf, B.pdf, kase.png
```
