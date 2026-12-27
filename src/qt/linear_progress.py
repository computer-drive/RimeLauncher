# !AI Generated
"""Material Design 风格的线性进度条。

同时实现了 Material 3（默认）与 Material 2 两套规范，动画时长、缓动曲线和
绘制顺序都取自 androidx 的 ``LinearProgressIndicator`` 源码：

* Material 3：1750 ms 一个周期，两条线、带间隙的轨道和末尾的 stop indicator。
* Material 2：1800 ms 一个周期，全宽轨道，无间隙和 stop indicator。

使用方式::

    bar = LinearProgressIndicator(progress=0.3)   # 确定性
    bar = LinearProgressIndicator()              # 不确定性（progress=None）

``progress`` 设为 0.0~1.0 即进入确定性状态，设为 ``None`` 进入不确定性状态。
不确定性动画只在控件可见时运行，隐藏后会自动停止，避免后台空转。
"""

from __future__ import annotations

import math
from typing import Literal

from PySide6.QtCore import QElapsedTimer, QPointF, QRectF, QSize, Qt, QTimer
from PySide6.QtGui import QColor, QPainter, QPalette, QPen
from PySide6.QtWidgets import QSizePolicy, QWidget

Variant = Literal["m2", "m3"]

# --- androidx.compose.material3 的常量（毫秒） ------------------------------
_M3_CYCLE_MS = 1750.0
# (delay, duration)：第一条线的头、尾，第二条线的头、尾
_M3_LINE_SPECS = ((0.0, 1000.0), (250.0, 1000.0), (650.0, 850.0), (900.0, 850.0))
_M3_EASING_BEZIER = (0.3, 0.0, 0.8, 0.15)  # EasingEmphasizedAccelerate

# --- androidx.compose.material 的常量（毫秒） -------------------------------
_M2_CYCLE_MS = 1800.0
_M2_LINE_SPECS = ((0.0, 750.0), (333.0, 850.0), (1000.0, 567.0), (1267.0, 533.0))
_M2_EASINGS_BEZIER = (
    (0.2, 0.0, 0.8, 1.0),  # first line head
    (0.4, 0.0, 1.0, 1.0),  # first line tail
    (0.0, 0.0, 0.65, 1.0),  # second line head
    (0.1, 0.0, 0.45, 1.0),  # second line tail
)

# --- Material 3 尺寸 token（px，在 Qt 里按逻辑像素处理） --------------------
_M3_HEIGHT = 4.0
_M3_STOP_SIZE = 4.0
_M3_TRACK_ACTIVE_GAP = 4.0  # MeasurementTokens.Space50

# --- 确定性进度的弹簧动画（ProgressIndicatorDefaults.ProgressAnimationSpec）
# SpringSpec(dampingRatio = 1, stiffness = 50, visibilityThreshold = 0.001)
_SPRING_OMEGA = math.sqrt(50.0)
_SPRING_VISIBILITY = 0.001
_SPRING_VELOCITY_VISIBILITY = 0.01  # 进度/秒，足够让画面停在肉眼不可见处

_DISABLED_ALPHA = 0.38
_TRACK_ALPHA = 0.24


def _cubic_bezier(x1: float, y1: float, x2: float, y2: float):
    """返回 CSS cubic-bezier 的 easing 函数，输入输出都在 [0, 1]。"""

    def bezier(t: float, p1: float, p2: float) -> float:
        return 3 * (1 - t) ** 2 * t * p1 + 3 * (1 - t) * t**2 * p2 + t**3

    def slope(t: float, p1: float, p2: float) -> float:
        return 3 * (1 - t) ** 2 * p1 + 6 * (1 - t) * t * (p2 - p1) + 3 * t**2 * (1 - p2)

    def ease(x: float) -> float:
        if x <= 0.0:
            return 0.0
        if x >= 1.0:
            return 1.0
        # 牛顿迭代；对边界附近的曲线用二分法兜底
        t = x
        for _ in range(8):
            err = bezier(t, x1, x2) - x
            if abs(err) < 1e-7:
                return bezier(t, y1, y2)
            d = slope(t, x1, x2)
            if abs(d) < 1e-6:
                break
            t = min(1.0, max(0.0, t - err / d))
        lo, hi = 0.0, 1.0
        for _ in range(24):
            t = (lo + hi) / 2
            if bezier(t, x1, x2) < x:
                lo = t
            else:
                hi = t
        return bezier((lo + hi) / 2, y1, y2)

    return ease


_M3_EASING = _cubic_bezier(*_M3_EASING_BEZIER)
_M2_EASINGS = tuple(_cubic_bezier(*b) for b in _M2_EASINGS_BEZIER)


def _clamp01(value: float) -> float:
    return min(1.0, max(0.0, value))


class LinearProgressBar(QWidget):
    """Material Design 线性进度条。

    参数
    ----
    progress      : 0.0~1.0 为确定性进度；None 为不确定性进度（默认）
    variant       : "m3"（默认，Material 3）或 "m2"（Material 2，与 Spinner 的时序一致）
    thickness     : 线宽，默认 4
    color         : 进度颜色；默认取调色板 Highlight
    track_color   : 轨道颜色；默认取进度颜色的 24% 透明度
    round_cap     : 是否圆头；M3 默认 True，M2 默认 False
    gap           : 进度与轨道之间的间隙；M3 默认 4，M2 默认 0
    stop_indicator: 确定态末尾的 stop indicator；M3 默认 True，M2 默认 False
    animate       : 确定性进度变化时是否使用 Material 弹簧动画，默认 True

    说明：M3 圆头时，间隙会再自动加一个线宽（Android 源码里为了容纳两端的圆帽），
    所以默认视觉间隙是 8px 而不是 4px；M3 的 stop indicator 复用 ``color``。
    """

    def __init__(
        self,
        parent: QWidget | None = None,
        *,
        progress: float | None = None,
        variant: Variant = "m3",
        thickness: float = _M3_HEIGHT,
        color: QColor | str | None = None,
        track_color: QColor | str | None = None,
        round_cap: bool | None = None,
        gap: float | None = None,
        stop_indicator: bool | None = None,
        animate: bool = True,
    ) -> None:
        super().__init__(parent)

        if variant not in ("m2", "m3"):
            raise ValueError(f"variant 只能是 'm2' 或 'm3'，收到 {variant!r}")
        if thickness <= 0:
            raise ValueError("thickness 必须大于 0")

        self._variant: Variant = variant
        self._thickness = float(thickness)
        self._color: QColor | None = QColor(color) if color is not None else None
        self._track_color: QColor | None = (
            QColor(track_color) if track_color is not None else None
        )
        self._round_cap = variant == "m3" if round_cap is None else bool(round_cap)
        self._gap = float(gap) if gap is not None else (
            _M3_TRACK_ACTIVE_GAP if variant == "m3" else 0.0
        )
        if self._gap < 0:
            raise ValueError("gap 不能为负数")
        self._stop_indicator = (
            variant == "m3" if stop_indicator is None else bool(stop_indicator)
        )
        self._animate = bool(animate)

        self._progress: float | None = None
        self._displayed_progress = 0.0
        self._target_progress = 0.0
        self._velocity = 0.0
        self._elapsed_ms = 0.0

        self._clock = QElapsedTimer()
        self._timer = QTimer(self)
        self._timer.setInterval(16)
        self._timer.setTimerType(Qt.TimerType.PreciseTimer)
        self._timer.timeout.connect(self._tick)

        if progress is not None:
            value = float(progress)
            value = 0.0 if math.isnan(value) else _clamp01(value)
            self._progress = value
            self._displayed_progress = value
            self._target_progress = value

        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setMinimumHeight(self._hint_height())

    # ---------------------------------------------------------------- 属性 API
    @property
    def progress(self) -> float | None:
        """当前进度；None 表示不确定性状态。"""
        return self._progress

    @progress.setter
    def progress(self, value: float | None) -> None:
        self.set_progress(value)

    @property
    def is_indeterminate(self) -> bool:
        return self._progress is None

    @property
    def variant(self) -> Variant:
        return self._variant

    def set_progress(self, value: float | None) -> None:
        """设置进度；传入 None 切换到不确定性状态。"""
        if value is None:
            if self._progress is None:
                return
            self._progress = None
            self._elapsed_ms = 0.0
            self._velocity = 0.0
            self._sync_timer()
            self.update()
            return

        numeric = float(value)
        if math.isnan(numeric):
            numeric = 0.0
        numeric = _clamp01(numeric)

        was_indeterminate = self._progress is None
        self._progress = numeric
        self._target_progress = numeric
        if was_indeterminate:
            # 从不确定态切回确定态：没有可继承的显示值，从 0 开始动画。
            self._displayed_progress = 0.0
            self._velocity = 0.0
        if not self._animate:
            self._displayed_progress = numeric
            self._velocity = 0.0

        self._sync_timer()
        self.update()

    def set_color(self, color: QColor | str | None) -> None:
        self._color = QColor(color) if color is not None else None
        self.update()

    def set_track_color(self, color: QColor | str | None) -> None:
        self._track_color = QColor(color) if color is not None else None
        self.update()

    def set_thickness(self, thickness: float) -> None:
        if thickness <= 0:
            raise ValueError("thickness 必须大于 0")
        self._thickness = float(thickness)
        self.setMinimumHeight(self._hint_height())
        self.updateGeometry()
        self.update()

    def set_round_cap(self, round_cap: bool) -> None:
        self._round_cap = bool(round_cap)
        self.update()

    def set_gap(self, gap: float) -> None:
        if gap < 0:
            raise ValueError("gap 不能为负数")
        self._gap = float(gap)
        self.update()

    def set_stop_indicator(self, enabled: bool) -> None:
        self._stop_indicator = bool(enabled)
        self.update()

    def set_animate(self, enabled: bool) -> None:
        self._animate = bool(enabled)
        if not self._animate and self._progress is not None:
            self._displayed_progress = self._target_progress
            self._velocity = 0.0
        self._sync_timer()
        self.update()

    def is_animating(self) -> bool:
        return self._timer.isActive()

    # ------------------------------------------------------------ 尺寸与事件
    def _hint_height(self) -> int:
        return max(1, math.ceil(self._thickness))

    def sizeHint(self) -> QSize:
        return QSize(240, self._hint_height())

    def minimumSizeHint(self) -> QSize:
        return QSize(48, self._hint_height())

    # -------------------------------------------------------------- 动画驱动
    def _spring_active(self) -> bool:
        return (
            abs(self._target_progress - self._displayed_progress) > 1e-7
            or abs(self._velocity) > 1e-5
        )

    def _sync_timer(self) -> None:
        should_run = self.isVisible() and (
            self._progress is None or (self._animate and self._spring_active())
        )
        if should_run:
            if not self._timer.isActive():
                self._clock.start()
                self._timer.start()
        elif self._timer.isActive():
            self._timer.stop()

    def _step_spring(self, dt: float) -> None:
        """临界阻尼弹簧的解析积分。

        SpringSpec(dampingRatio=1) 的位移满足 x'' + 2ωx' + ω²x = 0，
        其中 x = 当前显示进度 - 目标进度，ω = sqrt(stiffness)。
        """
        if dt <= 0 or not self._spring_active():
            return
        x = self._displayed_progress - self._target_progress
        v = self._velocity
        omega = _SPRING_OMEGA
        decay = math.exp(-omega * dt)
        c = v + omega * x
        new_x = (x + c * dt) * decay
        new_v = (v - omega * c * dt) * decay

        if (
            abs(new_x) <= _SPRING_VISIBILITY
            and abs(new_v) <= _SPRING_VELOCITY_VISIBILITY
        ):
            self._displayed_progress = self._target_progress
            self._velocity = 0.0
        else:
            self._displayed_progress = self._target_progress + new_x
            self._velocity = new_v

    def _advance(self, milliseconds: float) -> None:
        """把动画时钟推进指定毫秒（内部使用，便于测试与离屏渲染）。"""
        if milliseconds <= 0:
            return
        if self._progress is None:
            cycle = _M3_CYCLE_MS if self._variant == "m3" else _M2_CYCLE_MS
            self._elapsed_ms = (self._elapsed_ms + milliseconds) % cycle
        else:
            self._step_spring(milliseconds / 1000.0)
        self._sync_timer()
        self.update()

    def _tick(self) -> None:
        elapsed_ms = self._clock.nsecsElapsed() / 1_000_000.0
        self._clock.restart()
        # 确定性弹簧动画在系统休眠后不要瞬间跳完，限幅到 100ms。
        if self._progress is not None:
            elapsed_ms = min(elapsed_ms, 100.0)
        self._advance(elapsed_ms)

    def showEvent(self, event) -> None:  # noqa: N802
        super().showEvent(event)
        self._sync_timer()

    def hideEvent(self, event) -> None:  # noqa: N802
        self._timer.stop()
        super().hideEvent(event)

    # ---------------------------------------------------------------- 颜色
    def _active_color(self) -> QColor:
        color = (
            QColor(self._color)
            if self._color is not None
            else self.palette().color(QPalette.ColorRole.Highlight)
        )
        if not self.isEnabled():
            color.setAlphaF(color.alphaF() * _DISABLED_ALPHA)
        return color

    def _track_color_for(self, active: QColor) -> QColor:
        if self._track_color is not None:
            color = QColor(self._track_color)
            if not self.isEnabled():
                color.setAlphaF(color.alphaF() * _DISABLED_ALPHA)
            return color
        color = QColor(active)
        color.setAlphaF(color.alphaF() * _TRACK_ALPHA)
        return color

    # ---------------------------------------------------------------- 绘制
    def _is_rtl(self) -> bool:
        return self.layoutDirection() == Qt.LayoutDirection.RightToLeft

    def _gap_fraction(self, width: float) -> float:
        # M3：圆头且线宽不超过宽度时，gapSize 额外加一个线宽（给圆帽留位置）。
        adjusted = self._gap
        if self._round_cap and self._thickness <= width:
            adjusted += self._thickness
        return adjusted / width

    def _draw_segment(
        self,
        painter: QPainter,
        start_fraction: float,
        end_fraction: float,
        color: QColor,
        width: float,
    ) -> None:
        """画 [start, end] 这一段，对应 Compose 的 drawLinearIndicator。"""
        start, end = sorted((start_fraction, end_fraction))
        if end - start <= 1e-9:
            return

        x0, x1 = start * width, end * width
        if self._is_rtl():
            x0, x1 = width - x1, width - x0

        cy = self.height() / 2.0
        # Compose：Butt 或高度大于宽度时退化为 Butt，不再为圆帽缩进端点。
        use_round = self._round_cap and self._thickness <= width
        if use_round:
            radius = self._thickness / 2.0
            x0 = min(max(x0, radius), width - radius)
            x1 = min(max(x1, radius), width - radius)
            pen = QPen(
                color,
                self._thickness,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.RoundCap,
            )
        else:
            pen = QPen(
                color,
                self._thickness,
                Qt.PenStyle.SolidLine,
                Qt.PenCapStyle.FlatCap,
            )

        painter.setPen(pen)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        if use_round and abs(x1 - x0) <= 1e-6:
            # 极短的有效段在 Compose 中由圆帽显示为一个点。
            painter.drawEllipse(QPointF(x0, cy), self._thickness / 2.0, self._thickness / 2.0)
        else:
            painter.drawLine(QPointF(x0, cy), QPointF(x1, cy))

    def _draw_stop_indicator(self, painter: QPainter, width: float, color: QColor) -> None:
        stop_size = min(_M3_STOP_SIZE, self._thickness)
        # StopIndicatorTrailingSpace = 6，但默认 4px 高度时 offset 为 0。
        stop_offset = min((self._thickness - stop_size) / 2.0, 6.0)
        cy = self.height() / 2.0
        if self._is_rtl():
            cx = stop_size / 2.0 + stop_offset
        else:
            cx = width - stop_size / 2.0 - stop_offset

        painter.setPen(Qt.PenStyle.NoPen)
        painter.setBrush(color)
        if self._round_cap:
            radius = stop_size / 2.0
            painter.drawEllipse(QPointF(cx, cy), radius, radius)
        else:
            painter.drawRect(
                QRectF(cx - stop_size / 2.0, cy - stop_size / 2.0, stop_size, stop_size)
            )

    def _line_values(self, elapsed_ms: float) -> tuple[float, float, float, float]:
        """返回 (第一条线 head, 第一条线 tail, 第二条线 head, 第二条线 tail)。"""
        if self._variant == "m3":
            cycle, specs, easings = _M3_CYCLE_MS, _M3_LINE_SPECS, (_M3_EASING,) * 4
        else:
            cycle, specs, easings = _M2_CYCLE_MS, _M2_LINE_SPECS, _M2_EASINGS

        t = elapsed_ms % cycle
        values: list[float] = []
        for (delay, duration), easing in zip(specs, easings):
            local = t - delay
            if local <= 0:
                values.append(0.0)
            elif local >= duration:
                values.append(1.0)
            else:
                values.append(easing(local / duration))
        return values[0], values[1], values[2], values[3]

    def _paint_determinate(
        self, painter: QPainter, width: float, active: QColor, track: QColor
    ) -> None:
        progress = _clamp01(self._displayed_progress)

        if self._variant == "m2":
            self._draw_segment(painter, 0.0, 1.0, track, width)
            if progress > 0:
                self._draw_segment(painter, 0.0, progress, active, width)
            return

        gap = self._gap_fraction(width)
        track_start = progress + min(progress, gap)
        if track_start <= 1.0:
            self._draw_segment(painter, track_start, 1.0, track, width)
        if progress > 0:
            self._draw_segment(painter, 0.0, progress, active, width)
        if self._stop_indicator:
            self._draw_stop_indicator(painter, width, active)

    def _paint_indeterminate(
        self, painter: QPainter, width: float, active: QColor, track: QColor
    ) -> None:
        head1, tail1, head2, tail2 = self._line_values(self._elapsed_ms)

        if self._variant == "m2":
            self._draw_segment(painter, 0.0, 1.0, track, width)
            if head1 - tail1 > 0:
                self._draw_segment(painter, tail1, head1, active, width)
            if head2 - tail2 > 0:
                self._draw_segment(painter, tail2, head2, active, width)
            return

        gap = self._gap_fraction(width)

        # 第一条线之前的轨道
        if head1 < 1.0 - gap:
            start = head1 + gap if head1 > 0 else 0.0
            self._draw_segment(painter, start, 1.0, track, width)

        # 第一条线
        if head1 - tail1 > 0:
            self._draw_segment(painter, tail1, head1, active, width)

        # 两条线之间的轨道
        if tail1 > gap:
            start = head2 + gap if head2 > 0 else 0.0
            end = tail1 - gap if tail1 < 1.0 else 1.0
            self._draw_segment(painter, start, end, track, width)

        # 第二条线
        if head2 - tail2 > 0:
            self._draw_segment(painter, tail2, head2, active, width)

        # 第二条线之后的轨道
        if tail2 > gap:
            end = tail2 - gap if tail2 < 1.0 else 1.0
            self._draw_segment(painter, 0.0, end, track, width)

    def paintEvent(self, event) -> None:  # noqa: N802
        width = float(self.width())
        if width <= 0 or self.height() <= 0 or self._thickness <= 0:
            return

        painter = QPainter(self)
        try:
            painter.setRenderHint(QPainter.RenderHint.Antialiasing, True)
            active = self._active_color()
            track = self._track_color_for(active)
            if self._progress is None:
                self._paint_indeterminate(painter, width, active, track)
            else:
                self._paint_determinate(painter, width, active, track)
        finally:
            painter.end()


