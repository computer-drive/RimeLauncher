import sys

from PySide6.QtWidgets import QApplication

from src.excepthook import exception_hook
from src.main_window import MainWindow
from src.utils.logging import get_logger
from src.utils.translator import install_translator
from src.utils.fonts import apply_font

sys.excepthook = exception_hook

app = QApplication(sys.argv)

app.setStyleSheet('''
QMainWindow, QDialog {
    background-color: #ffffff;
}
''')

apply_font(app, 12)

install_translator(app)

if __name__ == "__main__":
    logger = get_logger("Main")
    

    logger.info("Rime Launcher 启动。")

    window = MainWindow()
    window.show()

    
    logger.info(f"Rime Launcher 退出（退出码：{app.exec()}）")



    

        
        



    