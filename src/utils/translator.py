
from PySide6.QtWidgets import QApplication
from PySide6.QtCore import QTranslator, QLocale, QLibraryInfo

from .logging import get_logger

def install_translator(app: QApplication):

    translator = QTranslator(app)

    translation_path = QLibraryInfo.location(QLibraryInfo.LibraryPath.TranslationsPath)

    if translator.load(QLocale.system(), "qtbase", "_", translation_path):
        app.installTranslator(translator)

        get_logger("Translator").info("Qt 国际化加载成功。")
    else:
        get_logger("Translator").error("Qt 国际化加载失败。")
    