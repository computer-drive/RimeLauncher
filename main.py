import sys

from PySide6.QtWidgets import QApplication
# import qt_material

from src.excepthook import exception_hook
from src.main_window import MainWindow

sys.excepthook = exception_hook

if __name__ == "__main__":
    app = QApplication([])

    # qt_material.apply_stylesheet(app, theme="light_blue.xml")


    window = MainWindow()
    window.show()
    app.exec()
        
        



    