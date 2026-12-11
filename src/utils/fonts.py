from __future__ import annotations 

from pathlib import Path
from PySide6.QtWidgets import QApplication
from PySide6.QtGui import QFontDatabase, QFont

from .logging import get_logger

ROOT = Path(__file__).parent.parent.parent

FONTS = [
    ROOT / "resources" / "fonts" / "NotoSansSC-Regular.ttf",
    ROOT / "resources" / "fonts" / "NotoSansSC-Bold.ttf",
    ROOT / "resources" / "fonts" / "NotoSansSC-Light.ttf",
]

FALLBACKS = [
    "Noto Sans CJK SC",     # Linux (Ubuntu/Fedora 默认装)
    "Microsoft YaHei UI",   # Windows
    "PingFang SC",          # macOS
]

def apply_font(app: QApplication, point_size: int = 12):
    # 加载字体，获取字体族
    families = []

    for font in FONTS:
        font_id = QFontDatabase.addApplicationFont(str(font))

        if font_id == -1:
            get_logger("Fonts").error(f"未能加载字体：{font}。")
            continue

        for family in QFontDatabase.applicationFontFamilies(font_id):
            if family not in families:
                # 去重加载字体族
                families.append(family)

    # 设置默认字体
    font = QFont()
    font.setFamilies([*families, *FALLBACKS])
    font.setPointSize(point_size)

    app.setFont(font)

    return font



    

