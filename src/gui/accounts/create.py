from typing import Literal, override

from PySide6.QtWidgets import (QDialog, QWidget, QRadioButton, QHBoxLayout,
    QPushButton, QVBoxLayout, QLabel, QStackedWidget, QButtonGroup, QMessageBox,
    QLineEdit,
)
from PySide6.QtGui import QFont, Qt, QCloseEvent
from PySide6.QtCore import Signal

from ...utils.modal import show_modal
from ...qt.spinner import Spinner
lazy from ...services import AccountsService




class LoginMicrosoftAccount(QWidget):
    spinner: Spinner
    spinner_label: QLabel
    description_label: QLabel
    finish_button: QPushButton

    _parent: 'CreateAccountDialog'


    def __init__(self, parent: 'CreateAccountDialog'):
        super().__init__(parent)

        self._parent = parent

        self._parent.login_signal.connect(self.on_login_type_update)

        self.init_ui()

        

    def init_ui(self):
        
        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        self.setLayout(layout)

        self.description_label = QLabel()
        self.description_label.setTextFormat(Qt.TextFormat.RichText)
        self.description_label.setOpenExternalLinks(True) 
        self.description_label.setText(
            f'请稍等，正在准备登录Microsoft账户。'
        )
        layout.addWidget(self.description_label)

        layout.addStretch(1)

        hlayout = QHBoxLayout()
        layout.addLayout(hlayout)

        self.spinner = Spinner(size=30)
        self.spinner.start()
        hlayout.addWidget(self.spinner)

        self.spinner_label = QLabel("请稍等")
        hlayout.addWidget(self.spinner_label)

        hlayout.addStretch()

        self.finish_button = QPushButton("确认")
        self.finish_button.setVisible(False)
        self.finish_button.clicked.connect(self.on_finish_click)
        hlayout.addWidget(self.finish_button)



    def worker_update(self, progress: AccountsService.login_ms.Progress):
        match progress.message:
            case "LoginUrl":
                self.description_label.setText(
                    f"请在弹出的浏览器窗口中，或<a href=\"{progress.data["url"]}\">点击这里</a>登录Microsoft账户。"
                )
                self.spinner_label.setText(
                    "等待登录"
                )
                self._parent.is_logging = True

            case "Error-MS":
                self.description_label.setText(
                    f"登录失败，你可能拒绝了登录请求。"
                )
                self.spinner_label.setText("")
                self.spinner.hide()

                self._parent.is_logging = False

            case "Error-CSRF":
                self.description_label.setText(
                    f"登录失败：<br>你的登录数据可能遭到篡改，无法继续。"
                )
                self.spinner_label.setText("")
                self.spinner.hide()

                self._parent.is_logging = False

            case "Error":
                self.description_label.setText(
                    f"登录失败：<br>{progress.data["error"]}"
                )
                self.spinner_label.setText("")
                self.spinner.hide()

                self._parent.is_logging = False

            case "LoggedIn":
                self.description_label.setText(
                    f"已登录到Microsoft账户。请等待程序完成后续操作。"
                )
                self.spinner_label.setText("正在登录")
                
            case "Success":
                self.description_label.setText(
                    f"登录成功。<br>用户名：{progress.data["username"]}"
                )
                self.spinner_label.setText("")
                self.spinner.hide()

                self._parent.is_logging = False
                self.finish_button.setVisible(True)


    def run_worker(self):
        worker = AccountsService.login_ms(self)

        worker.update.connect(self.worker_update)
        self._parent.close_signal.connect(lambda: self.on_close(worker))

        worker.start()

    def on_login_type_update(self):
        if self._parent.login_type == 1:
            
            self.run_worker()

    def on_close(self, worker: AccountsService.login_ms):
        worker.requestInterruption()

    def on_finish_click(self):
        self._parent.close()



class CreateAccountDialog(QDialog):
    login_type: Literal[1, 2, 3] = 1

    login_signal = Signal()
    close_signal = Signal()

    is_logging: bool = False

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)
        
        self.setWindowTitle("创建新账户")
        self.resize(600, 200)
        self.init_ui()

        # ! 这是让窗口关闭即销毁，防止QApplication退出时，仍然会调用closeEvent
        # ! 导致再次调用closeEvent
        self.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)

    @override
    def closeEvent(self, event: QCloseEvent):
        

        if self.is_logging:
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
                self.close_signal.emit()
                event.accept()
                
            else:
                event.ignore()
        else:
            self.close_signal.emit()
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

        continue_button = QPushButton("继续")
        continue_button.clicked.connect(self._next_tab)
        button_layout.addWidget(continue_button)

        return widget


        
    def _next_tab(self):
        self.tab_widget.setCurrentIndex(self.tab_widget.currentIndex() + 1)

        self.login_signal.emit()   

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
        self.tab_widget.addWidget(LoginMicrosoftAccount(self))



        



        