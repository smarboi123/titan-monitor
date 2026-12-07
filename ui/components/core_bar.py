"""Horizontal animated utilization bar for CPU cores and memory gauges."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QLinearGradient, QPainter
from PySide6.QtWidgets import QHBoxLayout, QLabel, QWidget


class AnimatedBarCanvas(QWidget):
    """Smooth horizontal progress bar painted with gradient fill."""

    def __init__(self, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        self._value = 0.0
        self._animated = 0.0
        self._animations_enabled = True
        self._accent = QColor("#00E5FF")
        self._secondary = QColor("#B84DFF")
        self._track = QColor("#222645")
        self._anim = QPropertyAnimation(self, b"animatedVal", self)
        self._anim.setDuration(240)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)
        self.setMinimumHeight(10)
        self.setMaximumHeight(14)

    def get_animated_val(self) -> float:
        return self._animated

    def set_animated_val(self, v: float) -> None:
        self._animated = v
        self.update()

    animatedVal = Property(float, get_animated_val, set_animated_val)

    def set_colors(self, accent: str, secondary: str, track: str) -> None:
        self._accent = QColor(accent)
        self._secondary = QColor(secondary)
        self._track = QColor(track)
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = enabled

    def set_value(self, pct: float) -> None:
        clamped = max(0.0, min(100.0, pct))
        self._value = clamped
        if not self._animations_enabled:
            self._anim.stop()
            self._animated = clamped
            self.update()
            return
        self._anim.stop()
        self._anim.setStartValue(self._animated)
        self._anim.setEndValue(clamped)
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        r = QRectF(0, 1, self.width(), self.height() - 2)
        radius = r.height() / 2.0

        p.setPen(Qt.PenStyle.NoPen)
        p.setBrush(self._track)
        p.drawRoundedRect(r, radius, radius)

        fill_w = r.width() * (self._animated / 100.0)
        if fill_w > 2.0:
            fill_rect = QRectF(r.left(), r.top(), fill_w, r.height())
            grad = QLinearGradient(fill_rect.topLeft(), fill_rect.topRight())
            grad.setColorAt(0.0, self._accent)
            grad.setColorAt(1.0, self._secondary)
            p.setBrush(grad)
            p.drawRoundedRect(fill_rect, radius, radius)


class CoreBarWidget(QWidget):
    """Single CPU core row: Core name | animated bar | % | MHz | Temp."""

    def __init__(self, core_index: int, parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)

        self.name_lbl = QLabel(f"C{core_index:02d}")
        self.name_lbl.setFixedWidth(32)
        self.name_lbl.setProperty("class", "MutedLabel")

        self.bar = AnimatedBarCanvas()

        self.pct_lbl = QLabel("0%")
        self.pct_lbl.setFixedWidth(44)
        self.pct_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.pct_lbl.setProperty("class", "MetricValue")

        self.freq_lbl = QLabel("")
        self.freq_lbl.setFixedWidth(68)
        self.freq_lbl.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.freq_lbl.setProperty("class", "MutedLabel")

        layout.addWidget(self.name_lbl)
        layout.addWidget(self.bar, 1)
        layout.addWidget(self.pct_lbl)
        layout.addWidget(self.freq_lbl)

    def update_core(
        self,
        pct: float,
        freq_mhz: Optional[float] = None,
        temp_str: Optional[str] = None,
    ) -> None:
        self.bar.set_value(pct)
        self.pct_lbl.setText(f"{pct:.0f}%")
        if freq_mhz is not None:
            self.freq_lbl.setText(f"{freq_mhz:.0f} MHz")
        else:
            self.freq_lbl.setText("N/A")
        if temp_str:
            self.setToolTip(f"Utilization: {pct:.1f}% | Clock: {self.freq_lbl.text()} | Temp: {temp_str}")

    def apply_theme(self, accent: str, secondary: str, track: str, animations: bool) -> None:
        self.bar.set_colors(accent, secondary, track)
        self.bar.set_animations_enabled(animations)
