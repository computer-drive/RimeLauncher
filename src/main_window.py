from PySide6.QtWidgets import (QApplication, QPushButton,
    QVBoxLayout, QLabel, QWidget, QMainWindow,  QTabWidget, QStatusBar, QProgressBar
)
from PySide6.QtGui import QAction, QKeySequence, QActionGroup
from PySide6.QtCore import QRect

class MainWindow(QMainWindow):
    def __init__(self):
        super().__init__()

        self.setWindowTitle("Rime Launcher")
        self.setGeometry(QRect(0, 0, 800, 600))

        self.init_ui()
        self.create_menu()
        
        self.statusBar().showMessage("就绪")

    def create_menu(self):
        menubar = self.menuBar()

        #region instance_menu
        instance_menu = menubar.addMenu("实例(&I)")

        instance_install_action = QAction("安装(&I)", self)
        instance_install_action.setShortcut(QKeySequence.fromString("Ctrl+N"))
        instance_install_action.setStatusTip("安装新实例")
        instance_menu.addAction(instance_install_action)

        instance_open_action = QAction("导入(&O)", self)
        instance_open_action.setShortcut(QKeySequence.fromString("Ctrl+O"))
        instance_open_action.setStatusTip("导入实例包")
        instance_menu.addAction(instance_open_action)

        

        instance_menu.addSeparator()

        instance_manage_action = QAction("管理(&M)", self)
        instance_manage_action.setShortcut(QKeySequence.fromString("Ctrl+M"))
        instance_manage_action.setStatusTip("管理实例")
        instance_menu.addAction(instance_manage_action)
        #endregion

        accounts_menu = menubar.addMenu("账户(&A)")

        accounts = ["账户1", "账户2", "账户3"]

        account_group = QActionGroup(self)
        
        for account in accounts:
            account_action = QAction(account, self)
            account_action.setStatusTip(f"设置默认账户为 {account}")


            account_action.setCheckable(True)
            account_group.addAction(account_action)
            accounts_menu.addAction(account_action)

        accounts_menu.addSeparator()

        new_action = QAction("新建(&N)", self)
        new_action.setStatusTip("创建新账户")
        new_action.setShortcut(QKeySequence.fromString("Ctrl+Shift+N"))
        accounts_menu.addAction(new_action)

        manage_action = QAction("管理(&M)", self)
        manage_action.setStatusTip("管理账户")
        manage_action.setShortcut(QKeySequence.fromString("Ctrl+Shift+M"))
        accounts_menu.addAction(manage_action)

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


    def init_ui(self):
        widegt = QWidget()
        self.setCentralWidget(widegt)

        layout = QVBoxLayout()
        widegt.setLayout(layout)