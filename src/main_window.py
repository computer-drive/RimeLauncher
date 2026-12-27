from typing import override
from datetime import datetime
lazy import getpass

from PySide6.QtWidgets import ( 
    QPushButton,
    QHBoxLayout,
    QMenu,  
    QVBoxLayout, 
    QLabel, 
    QWidget, 
    QMainWindow,
    QStatusBar,
    QMessageBox,
)
from PySide6.QtGui import QAction, QKeySequence, QActionGroup, QFont, QShowEvent
from PySide6.QtCore import  Qt, Signal, Slot


lazy from .services import AccountsService
lazy from .gui.accounts import CreateAccountDialog
lazy from .gui.instances.create import CreateInstanceDialog
from .database import Accounts
from .utils.modal import show_modal
from .qt.spinner import Spinner


class MainWindow(QMainWindow):
    status_label: QLabel
    menu_account_group: QActionGroup
    title_label: QLabel
    accounts_menu: QMenu
    status_spinner: Spinner

    loaded = Signal()

    accounts: dict[Accounts, QAction]


    def __init__(self):
        super().__init__()

        self.menu_account_group = QActionGroup(self)
        self.menu_account_group.setExclusive(True)

        self.setWindowTitle("Rime Launcher")
        self.resize(800, 600)

        self.init_ui()
        self.create_menu()
        self.create_status_bar()

        self.accounts = {}

        self.worker = None


        self.loaded.connect(self.on_show)

    @override
    def showEvent(self, event: QShowEvent):
        super().showEvent(event)
        self.loaded.emit()

    def create_menu(self):
        menubar = self.menuBar()

        #region instance_menu
        instance_menu = menubar.addMenu("实例(&I)")

        instance_install_action = QAction("安装(&I)", self)
        instance_install_action.setShortcut(QKeySequence.fromString("Ctrl+N"))
        instance_install_action.setStatusTip("安装新实例")
        instance_install_action.triggered.connect(self.new_instance)
        instance_menu.addAction(instance_install_action)

        instance_open_action = QAction("导入(&O)", self)
        instance_open_action.setShortcut(QKeySequence.fromString("Ctrl+O"))
        instance_open_action.setStatusTip("导入实例包")
        instance_menu.addAction(instance_open_action)


        instance_manage_action = QAction("管理(&M)", self)
        instance_manage_action.setShortcut(QKeySequence.fromString("Ctrl+M"))
        instance_manage_action.setStatusTip("管理实例")
        instance_menu.addAction(instance_manage_action)
        #endregion

        self.accounts_menu = menubar.addMenu("账户(&A)")


        new_action = QAction("新建(&N)", self)
        new_action.setStatusTip("创建新账户")
        new_action.setShortcut(QKeySequence.fromString("Ctrl+Shift+N"))
        new_action.triggered.connect(self.new_account)
        self.accounts_menu.addAction(new_action)

        manage_action = QAction("管理(&M)", self)
        manage_action.setStatusTip("管理账户")
        manage_action.setShortcut(QKeySequence.fromString("Ctrl+Shift+M"))
        self.accounts_menu.addAction(manage_action)


        #region download_menu
        download_menu = menubar.addMenu("下载(&D)")

        mods_action = QAction("Mods", self)
        mods_action.setStatusTip("下载Mods")
        download_menu.addAction(mods_action)

        resources_action = QAction("资源包", self)
        resources_action.setStatusTip("下载资源包")
        download_menu.addAction(resources_action)

        shaderpack_action = QAction("光影包", self)
        shaderpack_action.setStatusTip("下载光影包")
        download_menu.addAction(shaderpack_action)

        world_action = QAction("世界", self)
        world_action.setStatusTip("下载世界")
        download_menu.addAction(world_action)

        download_menu.addSeparator()

        all_action = QAction("下载", self)
        all_action.setStatusTip("打开下载窗口")
        all_action.setShortcut(QKeySequence.fromString("Ctrl+D"))
        download_menu.addAction(all_action)
        #endregion

        # region settings_menu
        settings_menu = menubar.addMenu("设置(&S)")

        settings_action = QAction("偏好设置(&S)", self)
        settings_action.setShortcut(QKeySequence.fromString("Ctrl+S"))
        settings_action.setStatusTip("打开偏好设置窗口")
        settings_menu.addAction(settings_action)

        update_action = QAction("检查更新(&U)", self)
        update_action.setStatusTip("检查新版本")
        settings_menu.addAction(update_action)
        update_action.setShortcut(QKeySequence.fromString("Ctrl+U"))


        about_action = QAction("关于(&A)", self)
        about_action.setShortcut(QKeySequence.fromString("Ctrl+A"))
        about_action.setStatusTip("显示程序关于信息")
        settings_menu.addAction(about_action)


        #endregion

    def create_status_bar(self):
        
        status = QStatusBar()
        self.setStatusBar(status)
        

        # 左侧状态栏
        self.status_label = QLabel("就绪")
        status.addWidget(self.status_label)

        self.status_spinner = Spinner(self, size=24)
        self.status_spinner.start()
        self.status_spinner.setVisible(False)
        status.addPermanentWidget(self.status_spinner)

    def init_ui(self):
        # region 基础布局
        widegt = QWidget()
        self.setCentralWidget(widegt)

        
        layout = QHBoxLayout()
        widegt.setLayout(layout)

        left_widget = QWidget()
        left_layout = QVBoxLayout()
        left_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        left_widget.setLayout(left_layout)
        layout.addWidget(left_widget)

        right_widget = QWidget()
        right_layout = QVBoxLayout()
        right_layout.setAlignment(Qt.AlignmentFlag.AlignBottom)
        right_widget.setLayout(right_layout)
        layout.addWidget(right_widget)
        #endregion

        

        self.title_label = QLabel()
        font = QFont()
        font.setPointSize(20)
        font.setBold(True)
        self.title_label.setFont(font)
        left_layout.addWidget(self.title_label)

        

        tool_button = QPushButton(self)
        tool_button.setText("启动")
        right_layout.addWidget(tool_button)
    

    def on_show(self):
        self.status_label.setText("正在加载")
        self.status_spinner.setVisible(True)
        #region 更新标题

        now = datetime.now()
        
        greet = ""
        if 6 <= now.hour < 8:
            greet = "早上好"
        elif 8 <= now.hour < 12:
            greet = "上午好"
        elif 12 <= now.hour < 18:
            greet = "下午好"
        else:
            greet = "晚上好"

        username = getpass.getuser()

        self.title_label.setText(f"{greet}， {username}。")
        #endregion

        #region 更新账户菜单
        accounts, default_account_id = AccountsService.get_all()

        if len(accounts) > 0:
            self.accounts_menu.addSeparator()

        for i, account in enumerate(accounts):
            action = self.menu_account_group.addAction(account.name)

            action.setCheckable(True)
            action.triggered.connect(self.change_default_account)
            action.setChecked(account.id == default_account_id)

            self.accounts_menu.addAction(action)

            self.accounts[account] = action

        #endregion

        self.status_spinner.setVisible(False)
        self.status_label.setText("就绪")

    def new_account(self):
        show_modal(self, CreateAccountDialog(self))
    
    def new_instance(self):
        dialog = CreateInstanceDialog(self)
        dialog.show()   

    def change_default_account(self):
        current_account: Accounts | None = None

        for account, action in self.accounts.items():
            if action.isChecked():
                current_account = account
                break

        if current_account is None:
            return

        self.status_label.setText("正在切换账户")
        self.status_spinner.setVisible(True)

        for action in self.accounts.values():
            action.setEnabled(False)

    
        self.worker = AccountsService.set_default(current_account, self)
        self.worker.finished.connect(self.on_change_account_finished)
        self.worker.start()

    @Slot(str)
    def on_change_account_finished(self, result: str):

        self.status_label.setText("就绪")
        self.status_spinner.setVisible(False)

        for action in self.accounts.values():
            action.setEnabled(True)

        if result != "":
            QMessageBox.critical(self, "错误", f"切换账户失败：{result}")

        

                







