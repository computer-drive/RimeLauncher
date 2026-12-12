from typing import cast, override

from PySide6.QtWidgets import QDialog, QWidget
from PySide6.QtCore import QObject, QEvent
from PySide6.QtGui import QColor, Qt,  QPaintEvent, QPainter

class Mask(QWidget):
    color: QColor 
    '''在 parent 上显示一个半透明的遮罩组件'''

    def __init__(self,
        parent: QWidget,
        color: QColor | str | None = None,
    ):
        super().__init__(parent)

        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground, True)
        self.setGeometry(parent.rect())

        # 监听 parent 的 resize 事件，更新 mask 的几何形状
        self.installEventFilter(self)
        
        if color is not None:
            self.color = QColor(color)
        else:
            self.color = QColor(0, 0, 0, 140)

    @override
    def eventFilter(self, obj: QObject, event: QEvent):
        if obj is self.parentWidget() and event.type() == QEvent.Type.Resize:
            self.setGeometry(cast(QWidget, self.parentWidget()).rect())
        
        return super().eventFilter(obj, event)

    @override
    def paintEvent(self, event: QPaintEvent):
        painter = QPainter(self)
        
        painter.fillRect(self.rect(), self.color)



def show_modal(parent: QWidget, dialog: QDialog):
        '''在 parent 上显示一个半透明的 遮罩'''

        mask = Mask(parent)
        mask.show()
        mask.raise_() # 确保 mask 在 parent其他所有子窗口之上

        # dialog.setModal(True)

        try:
            return dialog.exec()
        finally:
            mask.hide()
            mask.deleteLater()


        