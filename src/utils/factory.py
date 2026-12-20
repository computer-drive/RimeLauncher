from __future__ import annotations
from typing import Callable, Any

lazy from PySide6.QtWidgets import QLayout, QWidget

def factory[T](
    base: T,
    *initializer: Callable[[T], Any]
) -> T:
    
    for init in initializer:
        init(base)

    return base

def layout[T: QLayout](
    lay: T,
    *initializer: Callable[[T], QWidget | None] | QWidget
) -> T:
    for init in initializer:
        if isinstance(init, Callable):
            result = init(lay)
            if isinstance(result, QWidget):
                lay.addWidget(result)

        else:
            lay.addWidget(init)

    return lay
