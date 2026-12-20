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

QScrollBar:vertical {
    background: #fff;
    width: 8px;
    margin: 0;
}
QScrollBar::handle:vertical {
    background: #c0c0c0;
    border-radius: 4px;
    min-height: 24px;
}
QScrollBar::handle:vertical:hover {
    background: #a0a0a0;
}
QScrollBar::add-line:vertical,
QScrollBar::sub-line:vertical {
    height: 0;                 /* 隐藏上下箭头按钮 */
}
QScrollArea {
    background-color: transparent;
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



    

        
        



    