# !AI Generated
"""Material Design 风格的不确定进度环。

动画参数直接移植自 androidx.compose.material 的 ``CircularProgressIndicator``
（M2 规范），这是 Android / Flutter / Material Web 上那颗 spinner 的真实时序：

    RotationDuration            = 1332 ms
    RotationsPerCycle           = 5
    StartAngleOffset            = -90°
    BaseRotationAngle           = 286°
    JumpRotationAngle           = 290°
    HeadAndTailAnimationDuration= 666 ms
    HeadAndTailDelayDuration    = 666 ms
    CircularEasing              = cubic-bezier(0.4, 0, 0.2, 1)

一个 1332 ms 的周期里：
  前 666 ms：尾角不动，头角以缓动从 0° 冲到 290°（弧长由 0 长到 290°）
  后 666 ms：头角停在 290°，尾角以缓动追上去（弧长缩回 0）
与此叠加：整体基准角每个周期匀速前进 286°，且每 1332 ms 瞬时跳 216°
（此时弧长为 0，所以看不见跳变）。这就是它"一边转一边像虫子一样伸缩"的来源。
"""

from __future__ import annotations
from typing import override
import math

from PySide6.QtCore import QElapsedTimer, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPalette, QPen, QPaintEvent, QShowEvent, QHideEvent
from PySide6.QtWidgets import QSizePolicy, QWidget

# --- Compose 里的常量（毫秒 / 度） ----------------------------------------
ROTATION_MS = 1332
ROTATIONS_PER_CYCLE = 5
START_ANGLE_OFFSET = -90.0
BASE_ROTATION_ANGLE = 286.0
JUMP_ROTATION_ANGLE = 290.0
HEAD_TAIL_MS = 666
ROTATION_ANGLE_OFFSET = (BASE_ROTATION_ANGLE + JUMP_ROTATION_ANGLE) % 360.0  # 216
_CIRCULAR_BEZIER = (0.4, 0.0, 0.2, 1.0)


def _cubic_bezier(x1: float, y1: float, x2: float, y2: float):
    """返回 easing 函数：输入 x∈[0,1]，输出 y。牛顿迭代解 x(t)=x。"""

    def bezier(t: float, p1: float, p2: float) -> float:
        return 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t ** 2 * p2 + t ** 3

    def slope(t: float, p1: float, p2: float) -> float:
        return 3 * (1 - t) ** 2 * p1 + 6 * (1 - t) * t * (p2 - p1) + 3 * t ** 2 * (1 - p2)

    def ease(x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        t = x
        for _ in range(8):
            err = bezier(t, x1, x2) - x
            if abs(err) < 1e-5:
                break
            d = slope(t, x1, x2)
            if abs(d) < 1e-6:
                break
            t -= err / d
            t = min(1.0, max(0.0, t))
        return bezier(t, y1, y2)

    return ease


_CIRCULAR_EASING = _cubic_bezier(*_CIRCULAR_BEZIER)


class Spinner(QWidget):
    """Material Design 风格的 indeterminate 进度环。

    参数
    ----
    size          : 期望边长（px）
    thickness     : 线宽，默认 4（Material 规范为 4dp）；大尺寸时可用 size 的 8% 左右
    color         : 弧线颜色，默认调色板 Highlight
    track         : 是否画一圈背景轨道（M3 风格），默认 False（M2 没有轨道）
    track_color   : 轨道颜色，默认取弧线颜色的 24% 透明度
    round_cap     : True=圆头（M3），False=方头（M2 默认）
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        size: int = 40,
        thickness: float | None = None,
        color: QColor | str | None = None,
        track: bool = False,
        track_color: QColor | str | None = None,
        round_cap: bool = True,
    ) -> None:
        super().__init__(parent)
        self._size = size
        self._thickness = float(thickness) if thickness else max(2.0, size * 0.10)
        self._color = QColor(color) if color is not None else None
        self._track = track
        self._track_color = QColor(track_color) if track_color is not None else None
        self._round_cap = round_cap

        self._elapsed_ms = 0.0
        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

        self._want_spin = False
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Fixed)

    # ---------------------------------------------------------------- API
    def start(self) -> None:
        self._want_spin = True
        if self.isVisible() and not self._timer.isActive():
            self._clock.start()
            self._timer.start()

    def stop(self) -> None:
        self._want_spin = False
        self._timer.stop()

    def is_spinning(self) -> bool:
        return self._timer.isActive()

    def set_spinning(self, spinning: bool) -> None:
        self.start() if spinning else self.stop()

    def set_color(self, color: QColor | str | None) -> None:
        self._color = QColor(color) if color is not None else None
        self.update()

    def set_thickness(self, thickness: float) -> None:
        self._thickness = max(1.0, float(thickness))
        self.update()

    def set_track(self, enabled: bool, color: QColor | str | None = None) -> None:
        self._track = enabled
        self._track_color = QColor(color) if color is not None else None
        self.update()

    # ------------------------------------------------------------ 几何/绘制
    @override
    def sizeHint(self) -> QSize:
        return QSize(self._size, self._size)

    @override
    def minimumSizeHint(self) -> QSize:
        return QSize(12, 12)

    @override
    def heightForWidth(self, w: int) -> int:
        return w

    @override
    def hasHeightForWidth(self) -> bool:
        return True

    def _tick(self) -> None:
        self._elapsed_ms += self._clock.restart()
        if self._elapsed_ms > 10 * ROTATION_MS:      # 长时间运行防浮点累积
            self._elapsed_ms %= (ROTATION_MS * ROTATIONS_PER_CYCLE)
        self.update()

    # -- 以下三个函数逐行对应 Compose 的实现 -------------------------------
    def _angles(self, t_ms: float) -> tuple[float, float]:
        """返回 (start_angle, sweep) —— 单位度，坐标为 Qt 习惯（逆时针为正）。"""
        cycle = t_ms % ROTATION_MS
        total_rotations = t_ms % (ROTATION_MS * ROTATIONS_PER_CYCLE)

        # 1) 整体基准角：每 1332ms 勾速 0→286°，另加一个每周期 +216° 的整数跳变
        base_rotation = BASE_ROTATION_ANGLE * (cycle / ROTATION_MS)
        jump_steps = int(total_rotations / ROTATION_MS)          # Int 动画，向下取整
        rotation_offset = (jump_steps * ROTATION_ANGLE_OFFSET) % 360.0
        offset = START_ANGLE_OFFSET + rotation_offset + base_rotation

        # 2) 头/尾：前一半长，后一半追上
        if cycle < HEAD_TAIL_MS:
            head = JUMP_ROTATION_ANGLE * _CIRCULAR_EASING(cycle / HEAD_TAIL_MS)
            tail = 0.0
        else:
            head = JUMP_ROTATION_ANGLE
            tail = JUMP_ROTATION_ANGLE * _CIRCULAR_EASING(
                (cycle - HEAD_TAIL_MS) / (ROTATION_MS - HEAD_TAIL_MS)
            )

        start = tail + offset
        sweep = max(head - tail, 0.0)
        return start, sweep

    def _line_color(self) -> QColor:
        color = QColor(self._color) if self._color is not None else self.palette().color(
            QPalette.ColorRole.Highlight
        )
        if not self.isEnabled():
            color.setAlphaF(color.alphaF() * 0.45)
        return color

    @override
    def paintEvent(self, event: QPaintEvent) -> None:                  # noqa: N802
        side = min(self.width(), self.height())
        if side <= 0:
            return
        thickness = self._thickness
        # 留 1px 余量：线宽的一半正好贴在控件边缘时会被控件矩形裁掉端点
        radius = side / 2.0 - thickness / 2.0 - 1.0
        if radius <= 0:
            return

        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
        rect = QRectF(
            self.width() / 2.0 - radius,
            self.height() / 2.0 - radius,
            2 * radius,
            2 * radius,
        )

        base = self._line_color()
        pen = QPen(
            base,
            thickness,
            Qt.PenStyle.SolidLine,
            Qt.PenCapStyle.RoundCap if self._round_cap else Qt.PenCapStyle.FlatCap,
        )
        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)

        if self._track:
            track = QColor(self._track_color) if self._track_color is not None else QColor(base)
            if self._track_color is None:
                track.setAlphaF(track.alphaF() * 0.24)
            painter.setPen(QPen(track, thickness, Qt.PenStyle.SolidLine, pen.capStyle()))
            painter.drawArc(rect, 0, 360 * 16)
            painter.setPen(pen)

        start, sweep = self._angles(self._elapsed_ms)
        # 圆头/方头会让端点比理论角度多出约半个线宽，向前补偿
        if pen.capStyle() != Qt.PenCapStyle.FlatCap:
            start += math.degrees(thickness / side)
        # Compose 的角度是屏幕坐标下顺时针；Qt 逆时针为正 → 取负
        painter.drawArc(rect, int(-start * 16), int(-max(sweep, 0.1) * 16))
        painter.end()

    @override
    def showEvent(self, event: QShowEvent) -> None:                   # noqa: N802
        super().showEvent(event)
        if self._want_spin and not self._timer.isActive():
            self._clock.start()
            self._timer.start()

    @override
    def hideEvent(self, event: QHideEvent) -> None:                   # noqa: N802
        self._timer.stop()
        super().hideEvent(event)


if __name__ == "__main__":
    import sys

    from PySide6.QtWidgets import QApplication, QHBoxLayout, QLabel, QVBoxLayout

    app = QApplication(sys.argv)
    win = QWidget()
    win.setWindowTitle("Material spinner demo")
    v = QVBoxLayout(win)
    for px in (20, 32, 48):
        row = QHBoxLayout()
        a = Spinner(win, size=px)
        a.start()
        b = Spinner(win, size=px, track=True)
        b.start()
        c = Spinner(win, size=px, color="#e01b24")
        c.start()
        row.addWidget(a)
        row.addWidget(b)
        row.addWidget(c)
        row.addWidget(QLabel(f"{px}px"))
        row.addStretch()
        
        v.addLayout(row)
    win.resize(360, 240)
    win.show()
    sys.exit(app.exec())
