from __future__ import annotations
from typing import Callable, Any

lazy from PySide6.QtWidgets import QLayout, QWidget, QBoxLayout

def factory[T](
    base: T,
    *initializer: Callable[[T], Any]
) -> T:
    
    for init in initializer:
        init(base)

    return base

def layout_factory[T: QBoxLayout](
    lay: T,
    *initializer: Callable[[T], QWidget | QBoxLayout | None] | QWidget | QBoxLayout
) -> T:
    '''
    布局工厂函数，用于创建布局并添加子组件。
    传入一个布局对象和多个初始化函数或子组件，根据是否为可调用对象或子组件，分别添加到布局中。
    '''
    for init in initializer:
        if isinstance(init, Callable):
            result = init(lay)
        else:
            result = init

        if isinstance(result, QWidget):
            lay.addWidget(result)
        elif isinstance(result, QBoxLayout):
            lay.addLayout(result)


    return lay
