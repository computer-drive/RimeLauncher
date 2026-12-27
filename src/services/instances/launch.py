from typing import override

from PySide6.QtWidgets import QWidget

from ...qt.thread import TaskThread
from ...database import Instances, use_database

class LaunchInstance(TaskThread):
    instance: Instances

    def __init__(self, instance: Instances, parent: QWidget):
        super().__init__(parent)

        self._instance = instance

    @override
    def run(self):
        pass
