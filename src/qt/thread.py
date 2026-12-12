from __future__ import annotations
from contextlib import contextmanager
from typing import TypedDict, override
from collections.abc import Generator
import json
import os
from threading import Event
import sys

from PySide6.QtWidgets import (QDialog,
    QWidget,
    QVBoxLayout,
    QHBoxLayout,
    QLabel,
    QPushButton,
)
from PySide6.QtSvgWidgets import QSvgWidget
from PySide6.QtCore import QThread, Signal, SignalInstance
from PySide6.QtGui import QCloseEvent
lazy from portalocker import Lock
lazy from portalocker import exceptions as lock_exc

from ..utils.paths import paths
from ..utils.icons import LOCK_CLOCK
from ..utils.logging import get_logger

class LockWaitingDialog(QDialog):


    pid: int | None = None
    description: str | None = None

    cancel_button: QPushButton

    cancel_event: Event

    def __init__(self, 
        cancel_event: Event,
        dialog_update_signal: SignalInstance,
        pid: int | None = None,
        description: str | None = None,
        parent: QWidget | None = None,
        

    ):
        super().__init__(parent)

        self.pid = pid
        self.description = description
        self.cancel_event = cancel_event
        self.lock_update = dialog_update_signal

        self.setWindowTitle("请等待")

        self.init_ui()

        self.resize(400, 200)

        # 当接收到
        self.lock_update.connect(self.close)


    def init_ui(self):

        layout = QVBoxLayout(self)
        self.setLayout(layout)

        header_layout = QHBoxLayout()
        layout.addLayout(header_layout)

        icon = QSvgWidget(LOCK_CLOCK)
        icon.setFixedSize(64, 64)
        header_layout.addWidget(icon)


        right_layout = QVBoxLayout()
        header_layout.addLayout(right_layout)
        
        title_label = QLabel("任务繁忙")

        title_label.setStyleSheet("font-size: 16pt; font-weight: bold;")
        right_layout.addWidget(title_label)

        description_label = QLabel(
            f'''当前任务未能获取到锁。其他任务正在运行中，程序正在等待其他任务完成。
持有锁的进程：{self.pid}
描述：{self.description}

已等待 0 秒。
''')
        description_label.setWordWrap(True)
        right_layout.addWidget(description_label)

        self.cancel_button = QPushButton("取消")
        self.cancel_button.clicked.connect(self.cancel)
        layout.addWidget(self.cancel_button)

    @override
    def closeEvent(self, event: QCloseEvent):
        self.cancel_event.set()

        super().closeEvent(event)

    def cancel(self):
        self.cancel_event.set()
        self.close()

class LockDescriptionFile(TypedDict):
    pid: int
    description: str


class FailedToGetLock(Exception):
    origin: Exception

    def __init__(self, origin: Exception):
        super().__init__(f"获取锁失败：{origin}")
        self.origin = origin
        self.origin.__traceback__ = self.__traceback__

class Canceled(Exception):
    pass

        
class TaskThread(QThread):
    __failed_to_get_lock = Signal(int, str)
    __dialog_update_signal = Signal()

    __cancel_event : Event


    FailedToGetLock = FailedToGetLock
    Canceled = Canceled

    def __init__(self, parent: QWidget | None = None):
        # ! 这里故意不用传入的parent
        super().__init__(None)

        
        self._parent = parent

        self.__failed_to_get_lock.connect(self.__open_waiting_dialog)

        self.__cancel_event = Event()

    def __acquire_lock(self, description: str):
        '''
        获取锁。返回Lock对象。
        '''
        
        lock = Lock(paths.lock, "w", timeout=0)
        lock.__enter__()


        # 写入描述信息
        try:
            with open(paths.lock_description, "w") as f:
                f.write(json.dumps(    
                LockDescriptionFile(
                    pid=os.getpid(),
                    description=description,
                )
            ))
        except Exception:
            lock.__exit__(*sys.exc_info())

            raise


        return lock


    def __open_waiting_dialog(self, pid: int, description: str):
        dialog = LockWaitingDialog(
            cancel_event=self.__cancel_event,
            dialog_update_signal=self.__dialog_update_signal,
            pid=pid,
            description=description,
            parent=self._parent,
        )


        dialog.exec()
    
    @contextmanager
    def acquire_lock(self, description: str):
        # 清空取消事件
        self.__cancel_event.clear()


        lock: Lock | None = None

        try:
            lock = self.__acquire_lock(description)

        except lock_exc.AlreadyLocked:
            # 有其他任务正在运行中

            # 尝试打开锁文件
            with open(paths.lock_description, "r") as f:
                description_file: LockDescriptionFile = json.load(f)

            get_logger("Lock").warning(f"未能获取锁，其他任务正在进行。描述：{description_file['description']}（PID：{description_file['pid']}）")
            
            # 向UI线程发送信号，让它打开等待对话框
            self.__failed_to_get_lock.emit(description_file["pid"], description_file["description"])

            # 每隔1s就去检查锁是否被释放
    
            while True:
                if self.__cancel_event.wait(1):
                    # 用户点击了取消按钮
                    get_logger("Lock").warning("用户停止等待获取锁，未能获取锁。")
                    raise Canceled()
            
                try:
                    lock = self.__acquire_lock(description)
                except lock_exc.AlreadyLocked:
                    continue

                except Exception as e:
                    
                    get_logger("Lock").error(f"获取锁失败：{e}")

                    raise FailedToGetLock(e) from None
                
                else:
                    # 获取到锁
                    break

            get_logger("Lock").info("获取到了锁。")

            self.__dialog_update_signal.emit()
            

        except Canceled as e:
            raise e from None

        except Exception as e:
            get_logger("Lock").error(f"获取锁失败：{e}")

            raise FailedToGetLock(e) from None

        else:
            # 产出，enter结束
            yield

        finally:
            if lock:
                lock.__exit__(*sys.exc_info())
            

    def _run(self) -> Generator[None, None, None]:
        '''此方法子类需要重写，在此处编写任务逻辑。在合适的位置插入yield，
        表示检查是否请求中断。若中断，则调用_cancel方法，然后返回。
        '''

        raise NotImplementedError()

    def _cancel(self) -> None:
        '''此方法子类需要重写，在此处编写取消任务的逻辑。'''

        raise NotImplementedError()

    @override
    def run(self):
        for _ in self._run():
            if self.isInterruptionRequested():
                self._cancel()
                break
            
    
        
        
    