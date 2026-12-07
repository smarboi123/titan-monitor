"""Reusable styled card and key-value metric row widgets."""

from __future__ import annotations

from typing import Optional

from PySide6.QtCore import Qt
from PySide6.QtWidgets import QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget


class TitanCard(QFrame):
    """Styled card container with consistent padding and header."""

    def __init__(
        self,
        title: Optional[str] = None,
        subtitle: Optional[str] = None,
        parent: Optional[QWidget] = None,
    ) -> None:
        super().__init__(parent)
        self.setProperty("class", "TitanCard")
        self.setObjectName("TitanCard")
        self.root_layout = QVBoxLayout(self)
        self.root_layout.setContentsMargins(14, 12, 14, 12)
        self.root_layout.setSpacing(8)

        self.header_layout = QHBoxLayout()
        self.header_layout.setSpacing(8)
        self.title_label: Optional[QLabel] = None
        self.subtitle_label: Optional[QLabel] = None

        if title:
            self.title_label = QLabel(title)
            self.title_label.setProperty("class", "CardTitle")
            self.header_layout.addWidget(self.title_label)
            self.header_layout.addStretch()
            if subtitle:
                self.subtitle_label = QLabel(subtitle)
                self.subtitle_label.setProperty("class", "MutedLabel")
                self.header_layout.addWidget(self.subtitle_label)
            self.root_layout.addLayout(self.header_layout)

    def add_header_widget(self, widget: QWidget) -> None:
        self.header_layout.addWidget(widget)


class MetricRow(QWidget):
    """Compact key -> value row with optional tooltip for unavailable reasons."""

    def __init__(self, label: str, value: str = "N/A", parent: Optional[QWidget] = None) -> None:
        super().__init__(parent)
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 2, 0, 2)
        layout.setSpacing(8)

        self.key_label = QLabel(label)
        self.key_label.setProperty("class", "MutedLabel")
        self.val_label = QLabel(value)
        self.val_label.setProperty("class", "MetricValue")
        self.val_label.setAlignment(Qt.AlignmentFlag.AlignRight | Qt.AlignmentFlag.AlignVCenter)
        self.val_label.setTextInteractionFlags(Qt.TextInteractionFlag.TextSelectableByMouse)

        layout.addWidget(self.key_label)
        layout.addStretch()
        layout.addWidget(self.val_label)

    def set_value(self, value: str, tooltip: Optional[str] = None, accent: bool = False) -> None:
        self.val_label.setText(value)
        self.val_label.setToolTip(tooltip or "")
        self.val_label.setProperty("class", "AccentValue" if accent else "MetricValue")
        self.val_label.style().unpolish(self.val_label)
        self.val_label.style().polish(self.val_label)
