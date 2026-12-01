"""Uygulama giriş noktası."""
from __future__ import annotations

import sys
import traceback


def main(argv=None):
    from PySide6.QtCore import Qt, QTranslator, QLibraryInfo, QLocale
    from PySide6.QtWidgets import QApplication, QMessageBox
    from .ui.main_window import MainWindow, APP

    argv = sys.argv if argv is None else argv
    app = QApplication(argv)
    app.setApplicationName("PDFAtolyesi")
    app.setApplicationDisplayName(APP)
    # Qt'nin kendi düğme ve diyaloglarını Türkçeleştir
    tr = QTranslator(app)
    if tr.load(QLocale("tr_TR"), "qtbase", "_", QLibraryInfo.path(QLibraryInfo.TranslationsPath)):
        app.installTranslator(tr)

    def excepthook(etype, value, tb):
        msg = "".join(traceback.format_exception(etype, value, tb))
        sys.stderr.write(msg)
        QMessageBox.critical(None, APP, f"Beklenmeyen bir hata oluştu. Düzenlemeleriniz duruyor; "
                                        f"lütfen farklı bir adla kaydedin.\n\n{value}")
    sys.excepthook = excepthook

    w = MainWindow()
    w.show()
    files = [a for a in argv[1:] if a.lower().endswith(".pdf")]
    if files:
        w.open_file(files[0])
    return app.exec()
