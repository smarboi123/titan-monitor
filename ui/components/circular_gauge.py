"""Animated circular arc utilization gauge using QPainter and QPropertyAnimation."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Property, QEasingCurve, QPropertyAnimation, QRectF, Qt
from PySide6.QtGui import QColor, QConicalGradient, QFont, QPainter, QPen
from PySide6.QtWidgets import QWidget


class CircularGauge(QWidget):
    """Modern gaming-overlay style circular gauge with animated value transitions."""

    def __init__(
        self,
        title: str = "CPU",
        unit: str = "%",
        max_value: float = 100.0,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self._title = title
        self._unit = unit
        self._max_value = max_value
        self._target_value: Optional[float] = 0.0
        self._animated_value: float = 0.0
        self._subtitle: str = ""
        self._animations_enabled: bool = True

        self._accent_color = QColor("#00E5FF")
        self._secondary_color = QColor("#B84DFF")
        self._track_color = QColor("#24284A")
        self._text_color = QColor("#F1F5FF")
        self._muted_color = QColor("#9BA4D0")

        self._anim = QPropertyAnimation(self, b"animatedValue", self)
        self._anim.setDuration(320)
        self._anim.setEasingCurve(QEasingCurve.Type.OutCubic)

        self.setMinimumSize(170, 170)

    def get_animated_value(self) -> float:
        return self._animated_value

    def set_animated_value(self, val: float) -> None:
        self._animated_value = val
        self.update()

    animatedValue = Property(float, get_animated_value, set_animated_value)

    def set_theme_colors(
        self,
        accent: str,
        secondary: str,
        track: str,
        text: str,
        muted: str,
    ) -> None:
        self._accent_color = QColor(accent)
        self._secondary_color = QColor(secondary)
        self._track_color = QColor(track)
        self._text_color = QColor(text)
        self._muted_color = QColor(muted)
        self.update()

    def set_animations_enabled(self, enabled: bool) -> None:
        self._animations_enabled = enabled

    def set_value(self, value: Optional[float], subtitle: str = "") -> None:
        self._subtitle = subtitle
        self._target_value = value
        if value is None:
            self._anim.stop()
            self._animated_value = 0.0
            self.update()
            return

        clamped = max(0.0, min(self._max_value, float(value)))
        if not self._animations_enabled:
            self._anim.stop()
            self._animated_value = clamped
            self.update()
            return

        self._anim.stop()
        self._anim.setStartValue(self._animated_value)
        self._anim.setEndValue(clamped)
        self._anim.start()

    def paintEvent(self, event) -> None:  # noqa: N802
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)

        w = self.width()
        h = self.height()
        side = min(w, h) - 20
        if side <= 20:
            return

        rect = QRectF((w - side) / 2.0, (h - side) / 2.0, side, side)
        pen_width = max(10.0, side * 0.085)

        start_angle_deg = 225.0
        span_total_deg = -270.0  # clockwise 270 deg arc

        # Track arc
        track_pen = QPen(self._track_color, pen_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
        painter.setPen(track_pen)
        painter.drawArc(rect, int(start_angle_deg * 16), int(span_total_deg * 16))

        ratio = 0.0
        if self._target_value is not None and self._max_value > 0:
            ratio = max(0.0, min(1.0, self._animated_value / self._max_value))

        if ratio > 0.002:
            span_deg = span_total_deg * ratio

            # Subtle outer glow
            glow_color = QColor(self._accent_color)
            glow_color.setAlpha(60)
            glow_pen = QPen(glow_color, pen_width + 6.0, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(glow_pen)
            painter.drawArc(rect, int(start_angle_deg * 16), int(span_deg * 16))

            # Gradient active arc
            grad = QConicalGradient(rect.center(), 225.0)
            grad.setColorAt(0.0, self._accent_color)
            grad.setColorAt(0.65, self._secondary_color)
            grad.setColorAt(1.0, self._accent_color)
            arc_pen = QPen(grad, pen_width, Qt.PenStyle.SolidLine, Qt.PenCapStyle.RoundCap)
            painter.setPen(arc_pen)
            painter.drawArc(rect, int(start_angle_deg * 16), int(span_deg * 16))

        # Title (top inside arc)
        painter.setPen(self._muted_color)
        title_font = QFont(self.font())
        title_font.setPointSize(max(9, int(side * 0.065)))
        title_font.setBold(True)
        painter.setFont(title_font)
        painter.drawText(
            QRectF(rect.left(), rect.top() + side * 0.20, rect.width(), side * 0.16),
            Qt.AlignmentFlag.AlignCenter,
            self._title.upper(),
        )

        # Center value
        painter.setPen(self._text_color)
        val_font = QFont(self.font())
        val_font.setPointSize(max(14, int(side * 0.155)))
        val_font.setBold(True)
        painter.setFont(val_font)
        val_text = "N/A" if self._target_value is None else f"{self._animated_value:.0f}{self._unit}"
        painter.drawText(
            QRectF(rect.left(), rect.top() + side * 0.34, rect.width(), side * 0.28),
            Qt.AlignmentFlag.AlignCenter,
            val_text,
        )

        # Bottom subtitle
        if self._subtitle:
            painter.setPen(self._muted_color)
            sub_font = QFont(self.font())
            sub_font.setPointSize(max(8, int(side * 0.058)))
            painter.setFont(sub_font)
            painter.drawText(
                QRectF(rect.left() + 8, rect.top() + side * 0.66, rect.width() - 16, side * 0.18),
                Qt.AlignmentFlag.AlignCenter,
                self._subtitle,
            )
