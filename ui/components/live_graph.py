"""High-performance real-time PyQtGraph widget with hover tooltips and stats."""

from __future__ import annotations

from typing import List, Optional

import numpy as np
import pyqtgraph as pg
from PySide6.QtCore import Qt
from PySide6.QtGui import QColor, QCursor
from PySide6.QtWidgets import QHBoxLayout, QLabel, QToolTip, QVBoxLayout, QWidget

from core.history_buffer import SeriesStats
from themes import ThemePalette
from ui.components.metric_card import TitanCard


pg.setConfigOptions(antialias=True)


class LiveGraphWidget(TitanCard):
    """Real-time PyQtGraph plot card with Cur/Min/Max/Avg stats and hover tooltip."""

    def __init__(
        self,
        metric_key: str,
        title: str,
        unit: str,
        is_percent: bool = False,
        min_height: int = 210,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(title=title, parent=parent)
        self.metric_key = metric_key
        self._unit = unit
        self._is_percent = is_percent
        self._line_color = QColor("#00E5FF")
        self._x_data: List[float] = []
        self._y_data: List[float] = []

        # Stats bar in card header
        self.stats_label = QLabel("Cur: N/A  |  Min: N/A  |  Max: N/A  |  Avg: N/A")
        self.stats_label.setProperty("class", "MutedLabel")
        self.add_header_widget(self.stats_label)

        # PyQtGraph PlotWidget
        self.plot = pg.PlotWidget()
        self.plot.setMinimumHeight(min_height)
        self.plot.setMenuEnabled(False)
        self.plot.setMouseEnabled(x=False, y=False)
        self.plot.hideButtons()
        self.plot.showGrid(x=True, y=True, alpha=0.22)
        self.plot.setLabel("left", unit)
        self.plot.setLabel("bottom", "Time (s)")

        self._curve = self.plot.plot(
            [], [],
            pen=pg.mkPen(self._line_color, width=2.2),
            fillLevel=0.0,
            brush=pg.mkBrush(self._line_color.red(), self._line_color.green(), self._line_color.blue(), 42),
        )

        # Crosshair for hover inspection
        self._vline = pg.InfiniteLine(angle=90, movable=False, pen=pg.mkPen("#FFFFFF", width=1, style=Qt.PenStyle.DashLine))
        self._vline.setVisible(False)
        self.plot.addItem(self._vline, ignoreBounds=True)

        self._hover_dot = pg.ScatterPlotItem(size=8, pen=pg.mkPen("#FFFFFF", width=1.5), brush=pg.mkBrush(self._line_color))
        self._hover_dot.setVisible(False)
        self.plot.addItem(self._hover_dot)

        self._proxy = pg.SignalProxy(
            self.plot.scene().sigMouseMoved,
            rateLimit=45,
            slot=self._on_mouse_moved,
        )

        self.root_layout.addWidget(self.plot)

    def set_unit(self, unit: str) -> None:
        if unit != self._unit:
            self._unit = unit
            self.plot.setLabel("left", unit)

    def apply_theme(self, palette: ThemePalette, color_override: Optional[str] = None) -> None:
        hex_color = color_override or palette.default_graph_colors.get(self.metric_key, palette.accent)
        self._line_color = QColor(hex_color)

        self.plot.setBackground(palette.bg_secondary)
        axis_pen = pg.mkPen(palette.border, width=1)
        text_color = palette.text_secondary
        for axis_name in ("left", "bottom"):
            ax = self.plot.getAxis(axis_name)
            ax.setPen(axis_pen)
            ax.setTextPen(text_color)

        self._curve.setPen(pg.mkPen(self._line_color, width=2.2))
        self._curve.setBrush(
            pg.mkBrush(self._line_color.red(), self._line_color.green(), self._line_color.blue(), 42)
        )
        self._vline.setPen(pg.mkPen(palette.text_secondary, width=1, style=Qt.PenStyle.DashLine))
        self._hover_dot.setBrush(pg.mkBrush(self._line_color))

    def update_data(
        self,
        x_vals: List[float],
        y_vals: List[float],
        stats: SeriesStats,
        window_seconds: int,
    ) -> None:
        self._x_data = x_vals
        self._y_data = y_vals

        if not x_vals:
            self._curve.setData([], [])
            self.stats_label.setText("Cur: N/A  |  Min: N/A  |  Max: N/A  |  Avg: N/A")
            self.plot.setXRange(-float(window_seconds), 0.0, padding=0.01)
            return

        x_arr = np.asarray(x_vals, dtype=float)
        y_arr = np.asarray(y_vals, dtype=float)
        self._curve.setData(x_arr, y_arr)

        self.plot.setXRange(-float(window_seconds), 0.0, padding=0.01)
        if self._is_percent:
            self.plot.setYRange(0.0, 100.0, padding=0.03)
        else:
            ymin = float(np.min(y_arr))
            ymax = float(np.max(y_arr))
            if abs(ymax - ymin) < 1e-3:
                pad = max(1.0, abs(ymax) * 0.15)
                self.plot.setYRange(max(0.0, ymin - pad), ymax + pad, padding=0.0)
            else:
                self.plot.enableAutoRange(axis="y", enable=True)

        u = self._unit
        self.stats_label.setText(
            f"Cur: {stats.current:.1f} {u}  |  "
            f"Min: {stats.minimum:.1f} {u}  |  "
            f"Max: {stats.maximum:.1f} {u}  |  "
            f"Avg: {stats.average:.1f} {u}"
        )

    def _on_mouse_moved(self, evt) -> None:
        pos = evt[0]
        if not self.plot.sceneBoundingRect().contains(pos) or not self._x_data:
            self._vline.setVisible(False)
            self._hover_dot.setVisible(False)
            return

        vb = self.plot.plotItem.vb
        mouse_pt = vb.mapSceneToView(pos)
        x_target = mouse_pt.x()

        x_arr = np.asarray(self._x_data, dtype=float)
        idx = int(np.argmin(np.abs(x_arr - x_target)))
        nearest_x = self._x_data[idx]
        nearest_y = self._y_data[idx]

        # Only show hover if cursor is reasonably close to data range
        if abs(nearest_x - x_target) > max(2.0, (abs(self._x_data[0]) * 0.06)):
            self._vline.setVisible(False)
            self._hover_dot.setVisible(False)
            return

        self._vline.setPos(nearest_x)
        self._vline.setVisible(True)
        self._hover_dot.setData([nearest_x], [nearest_y])
        self._hover_dot.setVisible(True)

        t_str = "Now" if abs(nearest_x) < 0.5 else f"{nearest_x:.1f}s"
        QToolTip.showText(
            QCursor.pos(),
            f"{self.title_label.text() if self.title_label else self.metric_key}\n"
            f"Time: {t_str}  |  Value: {nearest_y:.2f} {self._unit}",
            self.plot,
        )
