from typing import Literal, override

from PySide6.QtWidgets import (QDialog, QWidget, QRadioButton, QHBoxLayout,
    QPushButton, QVBoxLayout, QLabel, QStackedWidget, QButtonGroup, QMessageBox,
    QLineEdit,
)
from PySide6.QtGui import QFont, Qt, QCloseEvent

from ...utils.modal import show_modal
from ...components.spinner import Spinner

class CreateAccountDialog(QDialog):
    login_type: Literal[1, 2, 3, None] = None

    logging: bool = False

    def __init__(self):
        super().__init__()
        
        self.setWindowTitle("创建新账户")
        self.resize(600, 200)
        self.init_ui()

    @override
    def closeEvent(self, event: QCloseEvent):
        if self.logging:
            box = QMessageBox(self)
            box.setIcon(QMessageBox.Icon.Question)
            box.setWindowTitle("取消登录")
            box.setText("确认取消登录吗？")
            box.setStandardButtons(
                QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.No
            )
            box.setWindowFlags(
                Qt.WindowType.Dialog |
                Qt.WindowType.CustomizeWindowHint |
                Qt.WindowType.WindowTitleHint |
                Qt.WindowType.WindowCloseButtonHint
            )
            box.setDefaultButton(QMessageBox.StandardButton.No)

            if show_modal(self, box) == QMessageBox.StandardButton.Yes:
                event.accept()
            else:
                event.ignore()
        else:
            event.accept()


    def init_select_tab(self):
        widget = QWidget()

        layout = QVBoxLayout()
        widget.setLayout(layout)

        layout.addWidget(QLabel(
            "请选择登录方式："
        ))        

        group = QButtonGroup()
        group.setExclusive(True)

        for radio, id in [
            (QRadioButton("Microsoft 登录"), 1),
            (QRadioButton("离线登录"), 2),
            (QRadioButton("第三方登录"), 3)
        ]:
            radio.setChecked(id == 1)
            layout.addWidget(radio)
            group.addButton(radio, id)

        def on_login_type_changed(id: Literal[1, 2, 3]):
            self.login_type = id

        group.buttonClicked.connect(on_login_type_changed)

        button_layout = QHBoxLayout()
        button_layout.setAlignment(Qt.AlignmentFlag.AlignRight)

        layout.addLayout(button_layout)

        continue_button = QPushButton("下一步")
        continue_button.clicked.connect(self._next_tab)
        button_layout.addWidget(continue_button)

        return widget

    def init_normal_login_tab(self):
        widget = QWidget()

        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        widget.setLayout(layout)

        label = QLabel()
        label.setTextFormat(Qt.TextFormat.RichText)
        label.setText(
            f'请在弹出的浏览器中登录Microsoft账户。或者<a href="https://www.microsoft.com/">点击这里</a>打开浏览器。'


        )
        layout.addWidget(label)

        hlayout = QHBoxLayout()
        layout.addLayout(hlayout)

        spinner = Spinner(size=24)
        spinner.start()
        hlayout.addWidget(spinner)

        hlayout.addWidget(QLabel("等待用户登录"))

        return widget


    def _next_tab(self):
        self.tab_widget.setCurrentIndex(self.tab_widget.currentIndex() + 1)

    def init_ui(self):
        layout = QVBoxLayout(self)


        title_label = QLabel("创建新账户")
        font = QFont()
        font.setPointSize(20)
        font.setBold(True)
        title_label.setFont(font)
        layout.addWidget(title_label)


        self.tab_widget = QStackedWidget()
        layout.addWidget(self.tab_widget)

        self.tab_widget.addWidget(self.init_select_tab())
        self.tab_widget.addWidget(self.init_normal_login_tab())

        self.logging = True


        



        