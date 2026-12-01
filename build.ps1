# PDF Atölyesi - Windows paketi üretir.
# Kullanım (proje klasöründe PowerShell):
#   powershell -ExecutionPolicy Bypass -File .\build.ps1          # testleri çalıştırır, sonra paketler
#   powershell -ExecutionPolicy Bypass -File .\build.ps1 -TestleriAtla
# Sonuç: dist\PDFAtolyesi\PDFAtolyesi.exe  (+ dist\PDFAtolyesi_Windows.zip)

param([switch]$TestleriAtla)

$ErrorActionPreference = "Stop"
Set-Location -Path $PSScriptRoot
[Console]::OutputEncoding = [System.Text.Encoding]::UTF8

function Adim($m) { Write-Host "`n==> $m" -ForegroundColor Cyan }
function Kontrol($m) { if ($LASTEXITCODE -ne 0) { Write-Host "HATA: $m" -ForegroundColor Red; exit 1 } }

Adim "Python aranıyor (3.12 veya 3.13, 64 bit)"
$pyExe = $null; $pyArg = @()
foreach ($v in @("3.13", "3.12", "3.11")) {
    try { & py "-$v" -c "import sys" 2>$null; if ($LASTEXITCODE -eq 0) { $pyExe = "py"; $pyArg = @("-$v"); break } } catch {}
}
if (-not $pyExe) {
    try { & python -c "import sys; assert sys.version_info >= (3,11)" 2>$null; if ($LASTEXITCODE -eq 0) { $pyExe = "python" } } catch {}
}
if (-not $pyExe) {
    Write-Host "Python 3.11+ bulunamadı. https://www.python.org/downloads/windows/ adresinden 64 bit Python 3.13 kurun" -ForegroundColor Red
    Write-Host "ve kurulumda 'Add python.exe to PATH' kutusunu işaretleyin." -ForegroundColor Red
    exit 1
}
& $pyExe @pyArg -c "import sys, struct; print(sys.version); assert struct.calcsize('P') == 8, '64 bit Python gerekli'"
Kontrol "64 bit Python gerekli"

Adim "Sanal ortam (.venv) hazırlanıyor"
if (-not (Test-Path ".venv\Scripts\python.exe")) {
    & $pyExe @pyArg -m venv .venv
    Kontrol "Sanal ortam oluşturulamadı"
}
$vpy = Resolve-Path ".venv\Scripts\python.exe"
& $vpy -m pip install --upgrade pip
& $vpy -m pip install -r requirements-dev.txt
Kontrol "Bağımlılıklar kurulamadı (internet bağlantısını kontrol edin)"

if (-not $TestleriAtla) {
    Adim "Kabul testleri çalıştırılıyor"
    $env:QT_QPA_PLATFORM = "offscreen"
    & $vpy -m pytest -q tests
    Kontrol "Testler başarısız; paket üretilmedi"
    Remove-Item Env:QT_QPA_PLATFORM
}

Adim "PyInstaller ile paketleniyor"
if (Test-Path build) { Remove-Item build -Recurse -Force }
if (Test-Path dist) { Remove-Item dist -Recurse -Force }
$haric = @("tkinter", "PySide6.QtQml", "PySide6.QtQuick", "PySide6.QtQuickWidgets", "PySide6.QtNetwork",
           "PySide6.QtSql", "PySide6.QtOpenGL", "PySide6.QtOpenGLWidgets", "PySide6.QtConcurrent",
           "PySide6.QtXml", "PySide6.QtDesigner", "PySide6.QtHelp", "PySide6.QtUiTools",
           "PySide6.QtSvgWidgets", "PySide6.QtTest", "PySide6.QtDBus")
$piArgs = @("--noconfirm", "--clean", "--windowed", "--name", "PDFAtolyesi",
          "--add-data", "pdf_atolyesi\fonts;pdf_atolyesi\fonts")
foreach ($m in $haric) { $piArgs += @("--exclude-module", $m) }
& $vpy -m PyInstaller @piArgs main.py
Kontrol "Paketleme başarısız"

Copy-Item README.md, KURULUM.md dist\PDFAtolyesi\ -ErrorAction SilentlyContinue
$exe = Resolve-Path "dist\PDFAtolyesi\PDFAtolyesi.exe"

Adim "Dağıtım ZIP'i oluşturuluyor"
Compress-Archive -Path dist\PDFAtolyesi\* -DestinationPath dist\PDFAtolyesi_Windows.zip -Force

Write-Host "`nTAMAM. Program: $exe" -ForegroundColor Green
Write-Host "Başka bilgisayara kopyalamak için: dist\PDFAtolyesi_Windows.zip (tüm klasör birlikte taşınmalı)" -ForegroundColor Green
