import sys

lazy from PySide6.QtWidgets import QApplication

lazy from src.excepthook import exception_hook
lazy from src.main_window import MainWindow
lazy from src.utils.logging import get_logger
lazy from src.utils.translator import install_translator
lazy from src.utils.fonts import apply_font
lazy from src.services.instances.monitor import run_monitor



if __name__ == "__main__":

    if len(sys.argv) > 1:
        run_monitor(sys.argv[1])
        sys.exit(0)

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


    logger = get_logger("Main")
    

    logger.info("Rime Launcher 启动。")

    window = MainWindow()
    window.show()

    
    logger.info(f"Rime Launcher 退出（退出码：{app.exec()}）")



    

        
        



    