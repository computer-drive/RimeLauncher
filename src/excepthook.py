import traceback
from types import TracebackType
import sys

from PySide6.QtWidgets import QDialog, QVBoxLayout, QLabel, QTextEdit, QHBoxLayout, QPushButton
from PySide6.QtGui import QFont
from PySide6.QtCore import Qt

from .utils.logging import get_logger


class ErrorDialog[T: BaseException](QDialog):

    def __init__(self, type: type[T], value: T, traceback: TracebackType):
        super().__init__()

        self.error_type = type
        self.error_value = value
        self.error_traceback = traceback

        self.setWindowTitle(f"错误 - {type.__name__}")

        self.setGeometry(100, 100, 400, 300)

        self.init_ui()


    def init_ui(self):
        layout = QVBoxLayout(self)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)

        title_label = QLabel(f"抱歉，程序出错了。")
        font = QFont()
        font.setPointSize(20)
        font.setBold(True)
        title_label.setFont(font)
        layout.addWidget(title_label)

        layout.addWidget(QLabel("这个错误未被处理。联系开发者来解决此问题。错误信息："))
        layout.addWidget(QLabel(f"{self.error_type.__name__}: {self.error_value.__str__()}"))

        traceback_edit = QTextEdit()
        traceback_edit.setPlainText(
            "".join(
                traceback.format_exception(self.error_type, self.error_value, self.error_traceback)
            )
        )
        traceback_edit.setReadOnly(True)
        layout.addWidget(traceback_edit)

        button_layout = QHBoxLayout()
        button_layout.addStretch(1)
        layout.addLayout(button_layout)
        
        close_button = QPushButton("退出")
        close_button.clicked.connect(lambda: sys.exit(1))
        button_layout.addWidget(close_button)

        continue_button = QPushButton("继续")
        continue_button.clicked.connect(lambda: self.close())

        button_layout.addWidget(continue_button)





def exception_hook[T: BaseException](type: type[T], value: T, traceback: TracebackType):
    get_logger().exception(value, exc_info=(type, value, traceback))

    dialog = ErrorDialog(type, value, traceback)
    dialog.exec()


