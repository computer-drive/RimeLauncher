import sys

from PySide6.QtWidgets import QApplication

from src.excepthook import exception_hook
from src.main_window import MainWindow

sys.excepthook = exception_hook



if __name__ == "__main__":
    app = QApplication([])



    window = MainWindow()
    window.show()
    app.exec()
        
        



    