#region
from __future__ import annotations
from typing import override, Literal
from dataclasses import dataclass
from collections import deque
import time

from PySide6.QtWidgets import (
    QWidget,
    QDialog,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QLineEdit,
    QPushButton,
    QCheckBox,
    QScrollArea,
    QStackedWidget,
    QSizePolicy,
    QToolButton,
    QListWidget,
    QTabWidget
)
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtCore import (
    Qt,
    QSize,
    QUrl,
    QObject,
    QEvent,
    Signal,
    QTimer,
    QElapsedTimer
)
from PySide6.QtGui import QShowEvent, QIcon, QDesktopServices, QMouseEvent, QColor

from ...qt.spinner import Spinner
from ...qt.linear_progress import LinearProgressBar
from ...services.instances import InstanceService
from ...database import MCVersions
from ...utils.icons import *
from ...utils.factory import factory, layout_factory
from ...utils.format import format_size
#endregion

#region 选择版本的相关组件
class VersionWidget(QWidget):
    clicked = Signal()

    _parent: VersionListWidget

    def __init__(self, version: MCVersions, parent: VersionListWidget):
        super().__init__(parent)

        self.version = version
        self._parent = parent

        self.init_ui()

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)

        self.installEventFilter(self)
        self.clicked.connect(self.on_clicked)

        
        self.setObjectName("versionWidget")
        
    def init_ui(self):
        layout = QHBoxLayout()
        self.setLayout(layout)

        icon = QSvgWidget(
            VERIFIED if self.version.type == "release" else
            SCIENCE if self.version.type == "snapshot" else ARCHIVE
        )
        icon.setStyleSheet("margin-right: 8px;")
        icon.setFixedSize(24, 24)
        layout.addWidget(icon)

        left_layout = QVBoxLayout()
        layout.addLayout(left_layout)

        title_label = QLabel(self.version.version)
        title_label.setStyleSheet("font-size: 12pt;")
        left_layout.addWidget(title_label)

        type_label = QLabel(
            ("正式版本" if self.version.type == "release" else 
            "快照版本" if self.version.type == "snapshot" else
            "远古版本") + f" 发布时间：{self.version.time.strftime('%Y-%m-%d')}"
        )
        type_label.setStyleSheet("font-size: 10pt;")
        left_layout.addWidget(type_label)

        layout.addStretch(1)

        self.show_wiki_button = QToolButton()
        self.show_wiki_button.setIcon(QIcon(GLOBE_BOOK))
        self.show_wiki_button.setFixedSize(36, 36)
        self.show_wiki_button.setIconSize(QSize(24, 24))
        self.show_wiki_button.clicked.connect(self.show_wiki)
        self.show_wiki_button.setToolTip("打开 Minecraft Wiki")

        layout.addWidget(self.show_wiki_button)

    def show_wiki(self):
        QDesktopServices.openUrl(QUrl(f"https://zh.minecraft.wiki/w/{self.version.version}"))

    def on_clicked(self):
        self._parent._parent.next_step(self.version)

    def on_query(self, query: ChooseVersionWidget.Query):
        is_visible = True
        
        # print(self.version.version, self.version.type, query.types)
        if self.version.type not in query.types:
            is_visible = False
        
        if query.keywords and self.version.version.lower().find(query.keywords.lower()) == -1:
            is_visible = False

        self.setVisible(is_visible)
        

    @override
    def eventFilter(self, obj: QObject, event: QEvent):
        if (
            isinstance(obj, QWidget) and 
            isinstance(event, QMouseEvent) and
            event.type() == QEvent.Type.MouseButtonRelease and
            event.button() == Qt.MouseButton.LeftButton and
            obj.rect().contains(event.position().toPoint())
        ):
            self.clicked.emit()
            return True

        return super().eventFilter(obj, event)

    
class VersionListWidget(QStackedWidget):
    
    list_layout: QVBoxLayout    # pyright: ignore[reportUninitializedInstanceVariable]
    spinner: Spinner             # pyright: ignore[reportUninitializedInstanceVariable]
    loading_label: QLabel       # pyright: ignore[reportUninitializedInstanceVariable]
    error_label: QLabel         # pyright: ignore[reportUninitializedInstanceVariable]

    version_widgets: 'list[VersionWidget]'
    
    def __init__(self, parent: ChooseVersionWidget):
        super().__init__(parent)

        self._parent = parent

        self.version_widgets = []

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setObjectName("versionListWidget")
        self.setStyleSheet('''#versionWidget {
            border: 1px solid #ccc; border-radius: 4px; padding: 10px
        }

        #versionWidget:hover {
            background-color: #e9e9e9;
        }

        #versionWidget QToolButton {
            border: 1px solid #ccc;                          
            border-radius: 18px;                  
            background-color: transparent;
            padding: 4px;                          
        }
        #versionWidget QToolButton:hover {
            background-color: #f0f0f0;
        }
        #versionWidget QToolButton:pressed {
            background-color: #e9e9e9;
        }
        #versionWidget QToolButton:disabled {
            background-color: #ccc;
        }

        QWidget {
            background-color: transparent;
            border: none;
        }
        ''')
        
        self.init_ui()

        self.setCurrentIndex(0)

        self._parent.query.connect(self.on_query)

    def _init_loading_widget(self):
        loading_widget = QWidget(self)
        

        loading_layout = QVBoxLayout(loading_widget)
        loading_layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_widget.setLayout(loading_layout)
        
        self.spinner = Spinner(self, size=56, thickness=4.48)
        self.spinner.start()
        loading_layout.addWidget(self.spinner, alignment=Qt.AlignmentFlag.AlignCenter)
        
        self.loading_label = QLabel("加载中")
        self.loading_label.setWordWrap(True)
        policy = self.loading_label.sizePolicy()
        policy = QSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Minimum)
        policy.setHeightForWidth(True)
        self.loading_label.setSizePolicy(policy)
        self.loading_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        loading_layout.setContentsMargins(0, 24, 0, 0)  # 上边距 18px
        self.loading_label.setStyleSheet('font-size: 16pt;')
        loading_layout.addWidget(self.loading_label)

        return loading_widget

    def _init_list_widget(self):
        list_widget = QScrollArea(self)
        list_widget.setWidgetResizable(True)

        scroll_widget = QWidget(list_widget)
        list_widget.setWidget(scroll_widget)

        self.list_layout = QVBoxLayout(scroll_widget)
        self.list_layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        scroll_widget.setLayout(self.list_layout)

        return list_widget

    def _init_error_widget(self):
        error_widget = QWidget()

        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        error_widget.setLayout(layout)

        error_icon = QSvgWidget(ERROR)
        error_icon.setFixedSize(56, 56)
        layout.addWidget(error_icon, alignment=Qt.AlignmentFlag.AlignCenter)

        self.error_label = QLabel("错误")
        self.error_label.setWordWrap(True)
        self.error_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        self.error_label.setStyleSheet('font-size: 16pt; margin-top: 18px;')
        layout.addWidget(self.error_label)

        return error_widget

    def _init_not_found_widget(self):
        not_found_widget = QWidget()

        layout = QVBoxLayout()
        layout.setAlignment(Qt.AlignmentFlag.AlignCenter)
        not_found_widget.setLayout(layout)
        not_found_icon = QSvgWidget(BLOCK)
        not_found_icon.setFixedSize(56, 56)
        layout.addWidget(not_found_icon, alignment=Qt.AlignmentFlag.AlignCenter)
        

        not_found_label = QLabel("未找到版本")
        not_found_label.setAlignment(Qt.AlignmentFlag.AlignCenter)
        not_found_label.setStyleSheet('font-size: 16pt; margin-top: 18px;')
        layout.addWidget(not_found_label)
        
        return not_found_widget

    def init_ui(self):
        self.addWidget(self._init_loading_widget())
        self.addWidget(self._init_list_widget())
        self.addWidget(self._init_error_widget())
        self.addWidget(self._init_not_found_widget())

    def clear_widgets(self):
        # 清空布局
        while self.list_layout.count():
            item = self.list_layout.takeAt(0)

            if item:
                widget = item.widget()
                if widget:
                    widget.deleteLater()

        self.version_widgets.clear()


    def add_version(self, version: MCVersions):
        '''设置版本列表'''
        version_widget = VersionWidget(version, self)

        version_widget.on_query(ChooseVersionWidget.Query(types=["release"], keywords=""))

        self.version_widgets.append(version_widget)

        self.list_layout.addWidget(version_widget)

    def on_query(self, query: ChooseVersionWidget.Query):
        for version_widget in self.version_widgets:
            version_widget.on_query(query)
        


        
class ChooseVersionWidget(QWidget):
    @dataclass
    class Query:
        types: list[Literal["release", "snapshot", "old_alpha", "old_beta"]]
        keywords: str

    query = Signal(Query)

    finished = Signal()

    release_checkbox: QCheckBox
    snapshot_checkbox: QCheckBox
    old_checkbox: QCheckBox

    current_version: MCVersions | None
    
    version_list_widget: VersionListWidget

    _parent: CreateInstanceDialog
    _fetched: bool
    _pending : deque[MCVersions]
    _timer: QTimer
    _count : int 
    _time: float | None = None

    def __init__(self, parent: CreateInstanceDialog):
        super().__init__(parent)

        self._parent = parent
        
        self.init_ui()

        self.current_version = None
        self._fetched = False
        self._pending = deque()
        self._timer = QTimer(self)
        self._timer.setInterval(0)
        self._timer.timeout.connect(self._pending_process)

        self._count = 0

    @override
    def showEvent(self, event: QShowEvent):
        super().showEvent(event)

        if not self._fetched:
            def on_finished(count: int):
                self._count = count
                
            factory(
                InstanceService.get_all_versions(self),
                lambda x: x.error.connect(self.on_error),
                lambda x: x.fetching.connect(self.on_fetching),
                lambda x: x.finished.connect(on_finished),
                lambda x: x.fetched.connect(self.on_fetched),
                lambda x: x.start(),
            )

            self.finished.connect(self.on_finished)
        
    
    def _pending_process(self):

        clock = QElapsedTimer()
        clock.start()

        BUDGETS = 1 / 60 * 1000

        while self._pending and clock.elapsed() < BUDGETS:
            version = self._pending.popleft()
            self.version_list_widget.add_version(version)

        if not self._pending:
            self._timer.stop()


            self.finished.emit()


    def on_fetched(self, version: MCVersions):
        if self._time is None:
            
            self._time = time.time()
        '''设置版本列表'''
        self._pending.append(version)

        if not self._timer.isActive():
            self._timer.start()


    def on_finished(self):

        self.bottom_label.setText(f"共 {self._count} 个版本")
        
        if self._count > 0:
            self.version_list_widget.setCurrentIndex(1)
            
            self.release_checkbox.setEnabled(True)
            self.snapshot_checkbox.setEnabled(True)
            self.old_checkbox.setEnabled(True)

            self.search_edit.setEnabled(True)

        else:
            self.version_list_widget.setCurrentIndex(3)

        self._fetched = True


    def on_fetching(self):
        self.version_list_widget.loading_label.setText(
            "正在下载版本列表"
        )
    
    def on_error(self, error: str):
        self.version_list_widget.error_label.setText(f"加载失败：{error}")
        self.version_list_widget.setCurrentIndex(2)

        self._fetched = True
        
    def on_query_changed(self):
        # 生成查询条件
        types: list[Literal["release", "snapshot", "old_alpha", "old_beta"]] = []
        if self.release_checkbox.isChecked():
            types.append("release")
        if self.snapshot_checkbox.isChecked():
            types.append("snapshot")

        if self.old_checkbox.isChecked():
            types.append("old_alpha")
            types.append("old_beta")

        # 发送查询信号
        self.query.emit(self.Query(types, self.search_edit.text()))


    def init_ui(self):
        layout = QVBoxLayout(self)
        self.setLayout(layout)

        title_label = QLabel("安装新实例")
        title_label.setStyleSheet('font-size: 20pt; font-weight: bold;')
        layout.addWidget(title_label)

        header_layout = QHBoxLayout()
        header_layout.setAlignment(Qt.AlignmentFlag.AlignLeft)
        layout.addLayout(header_layout)

        header_layout.addWidget(QLabel("显示："))

        self.release_checkbox = QCheckBox("正式版本", self)
        self.release_checkbox.setChecked(True)
        self.release_checkbox.setEnabled(False)
        self.release_checkbox.stateChanged.connect(self.on_query_changed)
        header_layout.addWidget(self.release_checkbox)

        self.snapshot_checkbox = QCheckBox("快照版本", self)
        self.snapshot_checkbox.setEnabled(False)
        self.snapshot_checkbox.stateChanged.connect(self.on_query_changed)
        header_layout.addWidget(self.snapshot_checkbox)

        self.old_checkbox = QCheckBox("远古版本", self)
        self.old_checkbox.setEnabled(False)
        self.old_checkbox.stateChanged.connect(self.on_query_changed)
        header_layout.addWidget(self.old_checkbox)

        search_layout = QHBoxLayout()
        layout.addLayout(search_layout)

        search_layout.addWidget(QLabel("搜索："))
        
        self.search_edit = QLineEdit(self)
        self.search_edit.setEnabled(False)
        self.search_edit.textChanged.connect(self.on_query_changed)
        self.search_edit.setPlaceholderText("例如：1.20.1")
        search_layout.addWidget(self.search_edit)


        self.version_list_widget = VersionListWidget(self)
        layout.addWidget(self.version_list_widget)

        self.bottom_label = QLabel(f"")
        layout.addWidget(self.bottom_label)

    def next_step(self, version: MCVersions):
        self._parent.set_current_version(version)

#endregion

class InstallWidget(QStackedWidget):
    version: MCVersions | None

    edit_instance_widget: EditInstanceWidget

    _parent: CreateInstanceDialog

    class EditInstanceWidget(QWidget):
        title_label: QLabel
        name_edit: QLineEdit
        error_label: QLabel
        
        _parent: InstallWidget
        _parent_dialog: CreateInstanceDialog

        instance_dir: str | None

        def __init__(self, parent: InstallWidget, dialog: CreateInstanceDialog):
            super().__init__(parent)

            self.instance_dir = None

            self._parent = parent
            self._parent_dialog = dialog

            self.init_ui()

        def init_ui(self):
            layout = QVBoxLayout(self)
            self.setLayout(layout)

            self.title_label = factory(
                QLabel("安装新实例：", self),
                lambda x: x.setStyleSheet('font-size: 20pt; font-weight: bold;'),
            )
            layout.addWidget(self.title_label)

            self.name_edit =factory(
                 QLineEdit(self),
                 lambda x: x.setPlaceholderText("例如：1.20.1"),
                 lambda x: x.returnPressed.connect(self.on_confirm),
            )
            self.error_label = factory(
                QLabel(self),
                lambda x: x.setVisible(False),
                lambda x: x.setStyleSheet('color: red; font-size: 8pt;')
            )

            layout.addLayout(layout_factory(
                QHBoxLayout(),
                QLabel("实例名称："),
                lambda x: x.addLayout(layout_factory(
                    QVBoxLayout(),
                    self.name_edit,
                    self.error_label,
                ))
            ))

            layout.addStretch(1)

            layout.addLayout(layout_factory(
                QHBoxLayout(),
                lambda x: x.setAlignment(Qt.AlignmentFlag.AlignRight),
                factory(
                    back_button := QPushButton("上一步"),
                    lambda x: x.clicked.connect(lambda:
                        self._parent_dialog.stack_widget.setCurrentIndex(0)
                    )
                ),
                factory(
                    next_button := QPushButton("下一步"),
                    lambda x: x.clicked.connect(self.on_confirm),
                    lambda x: x.setDefault(True),

                ),
                factory(
                    cancel_button := QPushButton("取消"),
                    lambda x: x.clicked.connect(lambda: self._parent_dialog.close())
                )
            ))
            self.back_button = back_button
            self.next_button = next_button
            self.cancel_button = cancel_button

        def on_confirm(self):
            self.name_edit.setEnabled(False)
            self.error_label.setVisible(False)
            self.next_button.setEnabled(False)
            self.cancel_button.setEnabled(False)
            self.back_button.setEnabled(False)

            instance_name = self.name_edit.text()


            if self._parent.version is None:
                raise ValueError("版本不能为空")

            worker = factory(
                InstanceService.prepare_install_instance(
                    self, self._parent.version, instance_name
                ),
                lambda x: x.finished.connect(self._on_finished)
            )
            worker.start()
        
        def _on_finished(self, result: InstanceService.prepare_install_instance.Result):
            self.name_edit.setEnabled(True)
            self.next_button.setEnabled(True)
            self.cancel_button.setEnabled(True)
            self.back_button.setEnabled(True)

            if result.status == "success":
                self.instance_dir = result.dir_name
                self._parent.setCurrentIndex(1)
            else:
                self.error_label.setVisible(True)

                match result.error:
                    case "disk":
                        self.error_label.setText(f"磁盘空间不足。（需要{format_size(result.download_size)}，当前可用{format_size(result.disk_size)}）")
                    case "dir_exist":
                        self.error_label.setText("实例目录已存在，请换一个名字。")
                    case "name_exist":
                        self.error_label.setText("实例名称已存在，请换一个名字。")
                    case "name_empty":
                        self.error_label.setText("实例名称不能为空。")
                    case None:
                        self.error_label.setVisible(False)

    class InstallInstanceWidget(QWidget):
        _parent: InstallWidget
        
        version: MCVersions | None
        instance_name: str | None

        download_progress: LinearProgressBar 
        download_info_label: QLabel
        download_speed_label: QLabel
        ref_progress: LinearProgressBar
        ref_label: QLabel
        log_list_view: QListWidget
        error_list_view: QListWidget
        status_label: QLabel
        worker: InstanceService.install_instance | None

        downloaded_size: int
        total_size: int

        built_ref_size: int
        total_ref_size: int


        def __init__(self, parent: InstallWidget):
            super().__init__(parent)

            self._parent = parent
            
            self.version = None
            self.instance_name = None
            self.downloaded_size = 0
            self.total_size = 0
            self.built_ref_size = 0
            self.total_ref_size = 0

            self.worker = None

            self.init_ui()

            self._parent._parent.request_close.connect(self.on_close)
        
        def init_ui(self):
            layout = QVBoxLayout(self)
            layout.setAlignment(Qt.AlignmentFlag.AlignTop)
            self.setLayout(layout)

            layout.addWidget(factory(
                title_label := QLabel("安装实例"),
                lambda x: x.setStyleSheet('font-size: 20pt; font-weight: bold;')
            ))
            self.title_label = title_label

            layout.addStretch(1)

            self.download_progress = LinearProgressBar(
                self,
                variant = "m2",
                progress = None,
                round_cap = True,
                thickness = 6,
                # track_color = QColor(Qt.GlobalColor.transparent),
            )
            self.download_info_label = factory(
                QLabel("下载文件：N/A", self),
            )
            self.download_speed_label = factory(
                QLabel("N/A", self),
            )
                                    
            self.ref_progress = LinearProgressBar(self,
                variant = "m2",
                progress = None,
                round_cap = True,
                thickness = 6,
                # track_color = QColor(Qt.GlobalColor.transparent),
            )
            self.ref_label = factory(
                QLabel("构建引用：N/A", self),
                # lambda x: x.setStyleSheet("font-size: 9pt;")
            )

            self.finish_label = factory(
                QLabel("信息"),
                lambda x: x.setWordWrap(True)
            )

            self.stack = factory(
                QStackedWidget(),
                lambda x: x.addWidget(factory(
                    QWidget(),
                    lambda x: x.setLayout(layout_factory(
                        QVBoxLayout(),
                        layout_factory(
                            QHBoxLayout(),
                            lambda x: x.setContentsMargins(0, 0, 0 ,0),
                            lambda x: x.setSpacing(0),
                            lambda x: x.addStretch(1),
                            lambda x: x.addLayout(layout_factory(
                                QVBoxLayout(),
                                self.download_progress,
                                layout_factory(
                                    QHBoxLayout(), 
                                    self.download_info_label,
                                    lambda x: x.addStretch(1),
                                    self.download_speed_label,  
                                )
                            ), stretch = 3),
                            lambda x: x.addStretch(1)
                        ),
                        lambda x: x.addSpacing(20),
                        layout_factory(
                            QHBoxLayout(),
                            lambda x: x.setContentsMargins(0, 0, 0 ,0),
                            lambda x: x.setSpacing(0),
                            lambda x: x.addStretch(1),
                            lambda x: x.addLayout(layout_factory(
                                QVBoxLayout(),
                                lambda x: x.setAlignment(Qt.AlignmentFlag.AlignTop),
                                self.ref_progress,
                                lambda x: x.addStretch(1),
                                self.ref_label,
                            ), stretch = 3),
                            lambda x: x.addStretch(1),
                        ),
                    ))
                )),
                lambda x: x.addWidget(factory(
                    QWidget(),
                    lambda y: y.setLayout(layout_factory(
                        QVBoxLayout(),
                        lambda z: z.setAlignment(Qt.AlignmentFlag.AlignTop),
                        self.finish_label,
                        lambda a: a.addWidget(factory(
                            QPushButton("确定"),
                            lambda x: x.clicked.connect(self._parent._parent.close)
                        ), alignment=Qt.AlignmentFlag.AlignRight)
                    ))
                ))
            )
            
            layout.addWidget(self.stack)

            layout.addStretch(1)

            self.log_list_view = factory(
                QListWidget(self),
                lambda x: x.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff),
                lambda x: x.setWordWrap(True)
            )
            self.error_list_view = factory(
                QListWidget(self),
                lambda x: x.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff),
                lambda x: x.setWordWrap(True)
            )
            
            layout.addWidget(factory(
                QTabWidget(self),
                lambda x: x.addTab(factory(
                    self.log_list_view,
                ), "日志"),
                lambda x: x.addTab(factory(
                    self.error_list_view,
                ), "错误")
            ), stretch = 3)

            layout.addLayout(layout_factory(
                QHBoxLayout(),
                factory(
                    spinner :=Spinner(self, size = 32),
                    lambda x: x.start()
                ),
                status_label := QLabel("N/A", self),
            ))
            self.status_label = status_label
            self.spinner = spinner

        @override
        def showEvent(self, event: QShowEvent):
            self._parent._parent.allow_close = False
            
            self.version = self._parent.version
            if self.version is None:
                raise ValueError("版本不能为空")

            if self._parent.edit_instance_widget.instance_dir is None:
                raise ValueError("实例目录不能为空")
            
            self.worker = InstanceService.install_instance(
                self._parent.edit_instance_widget.name_edit.text(),
                self._parent.edit_instance_widget.instance_dir,
                self.version,
                self
            )

            self.worker.update.connect(self.on_update)
            self.worker.start()


        def on_update(self, progress: InstanceService.install_instance.Progress):

            if progress.message is not None:
                self.log_list_view.addItem(progress.message)
                if self.log_list_view.count() > 100:
                    self.log_list_view.takeItem(0)

            if progress.description is not None:
                self.status_label.setText(progress.description)

            #region 更新进度
            update_progress = False
            if progress.update_size is not None:
                self.downloaded_size += progress.update_size
                update_progress = True
            
            if progress.total_size is not None:
                self.total_size = progress.total_size
                update_progress = True

            if progress.update_ref_count is not None:
                self.built_ref_size += progress.update_ref_count
                update_progress = True
            
            if progress.total_ref_count is not None:
                self.total_ref_size = progress.total_ref_count
                update_progress = True

            if update_progress:
                if self.total_size != 0:
                    self.download_progress.set_progress(
                        self.downloaded_size / self.total_size
                    )
                else:
                    self.download_progress.set_progress(None)
                
                if self.total_ref_size != 0:
                    self.ref_progress.set_progress(
                        self.built_ref_size / self.total_ref_size
                    )
                else:
                    self.ref_progress.set_progress(None)

                self.download_info_label.setText(
                    f"下载文件：{format_size(self.downloaded_size)} / {format_size(self.total_size)}"
                )
                
                self.download_speed_label.setText("TODO")

                self.ref_label.setText(
                    f"构建引用：{self.built_ref_size}/{self.total_ref_size}"
                )

            #endregion

            if progress.error:
                text = ""
                if progress.error.file:
                    text += str(progress.error.file.path)
                
                match progress.error.state:
                    case "download":
                        text += "下载时出错："
                    case "ref":
                        text += "引用时出错："
                    case "other":
                        text += "出错："
                
                text += str(progress.error.error)

            finished = False
            match progress.status:
                case "canceled":
                    self._parent._parent.allow_close = True
                    self._parent._parent.close()
                    return
                
                case "completed":
                    finished = True

                    self.title_label.setText("安装完成")
                    self.finish_label.setText(f"实例{self._parent.edit_instance_widget.name_edit.text()}安装成功。")

                case "failed":
                    finished = True

                    self.title_label.setText("安装失败")
                    self.finish_label.setText(f'''实例{self._parent.edit_instance_widget.name_edit.text()}安装失败。
{f"错误信息：{progress.error.error}\n" if progress.error is not None else ""}已下载的文件未被删除，可前往“磁盘空间”处清理。
''')
                case "lock_canceled":
                    finished = True

                    self.title_label.setText("安装失败")
                    self.finish_label.setText(f"未能获取锁：用户取消。安装实例需要等待其他操作完成后进行。")

            if finished:
                self.stack.setCurrentIndex(1)

                self.spinner.setVisible(False)
                self.status_label.setVisible(False)

        def on_close(self):
            if self.worker is not None and self.worker.isRunning():
                self.worker.requestInterruption()
            else:
                self._parent._parent.allow_close = True
                self._parent._parent.close()
            
       
    def __init__(self, parent: CreateInstanceDialog):
        super().__init__(parent)

        self._parent = parent
        self.version = None

        self.init_ui()

    def init_ui(self):
        self.edit_instance_widget = self.EditInstanceWidget(self, self._parent)
        self.install_instance_widget = self.InstallInstanceWidget(self)

        
        self.addWidget(self.edit_instance_widget)
        self.addWidget(self.install_instance_widget)

    @override
    def showEvent(self, event: QShowEvent):
        self.version = self._parent.current_version

        self.edit_instance_widget.title_label.setText(
            f"安装新实例：{self.version}"
        )



class CreateInstanceDialog(QDialog):
    choose_version_widget: ChooseVersionWidget
    stack_widget: QStackedWidget

    instance_name: str | None
    current_version: MCVersions | None

    allow_close: bool
    request_close = Signal()

    def __init__(self, parent: QWidget | None = None):
        super().__init__(parent)

        self.current_version = None
        self.instance_name = None

        self.allow_close = True

        self.setWindowTitle("安装新实例")

        self.resize(600, 500)
    
        self.init_ui()


    def init_ui(self):
        layout = QVBoxLayout(self)
        self.setLayout(layout)

        self.stack_widget = QStackedWidget(self)
        layout.addWidget(self.stack_widget)

        self.choose_version_widget = ChooseVersionWidget(self)
        self.stack_widget.addWidget(self.choose_version_widget)

        self.confirm_install_widget = InstallWidget(self)
        self.stack_widget.addWidget(self.confirm_install_widget)

    def set_current_version(self, version: MCVersions):
        '''设置当前选择的版本'''
        self.current_version = version

        self.stack_widget.setCurrentIndex(1)

    def set_instance_name(self, instance_name: str):
        self.instance_name = instance_name

        self.stack_widget.setCurrentIndex(2)

    @override
    def reject(self):
        self.request_close.emit()
        if self.allow_close:
            return super().reject()









