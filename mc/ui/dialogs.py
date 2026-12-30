"""Диалоги: подтверждение режима с обратным отсчётом и обычное подтверждение."""

from __future__ import annotations

import math
import time

from PySide6.QtCore import Qt, QTimer
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import QDialog, QVBoxLayout, QWidget

from . import theme
from .widgets import button, label, row


class _Base(QDialog):
    def __init__(self, parent: QWidget | None, title: str):
        super().__init__(parent)
        self.setWindowTitle(title)
        self.setModal(True)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(28, 24, 28, 22)
        self.body.setSpacing(14)
        self.body.addWidget(label(title, "headline", wrap=True))
        self.setMinimumWidth(460)

    def showEvent(self, event) -> None:
        theme.set_title_bar(self)
        super().showEvent(event)


def confirm(parent: QWidget, title: str, text: str, action: str, danger: bool = False) -> bool:
    dialog = _Base(parent, title)
    dialog.body.addWidget(label(text, wrap=True))
    cancel = button("Отмена", "text", dialog.reject)
    ok = button(action, "danger" if danger else "filled", dialog.accept)
    cancel.setDefault(True)
    dialog.body.addLayout(row(None, cancel, ok))
    return dialog.exec() == QDialog.Accepted


class KeepModeDialog(_Base):
    """«Сохранить эти параметры?» — без ответа режим откатывается."""

    def __init__(self, parent: QWidget, seconds: int):
        super().__init__(parent, "Сохранить этот режим экрана?")
        self.setWindowFlag(Qt.WindowStaysOnTopHint)
        self.deadline = time.monotonic() + seconds
        self.counter = label("", "display")
        self.counter.setAlignment(Qt.AlignCenter)
        self.body.addWidget(self.counter)
        self.body.addWidget(label(
            "Если изображение пропало, просто подождите — прежний режим вернётся сам.", wrap=True))
        back = button("Вернуть как было", "tonal", self.reject)  # Enter и Esc — откат
        keep = button("Оставить", "filled", self.accept)
        keep.setAutoDefault(False)
        back.setDefault(True)
        self.body.addLayout(row(None, back, keep))
        self.timer = QTimer(self)
        self.timer.timeout.connect(self._tick)
        self.timer.start(200)
        self._tick()

    def _tick(self) -> None:
        left = self.deadline - time.monotonic()
        self.counter.setText(f"{max(0, math.ceil(left))} с")
        if left <= 0:
            self.timer.stop()
            self.reject()

    def showEvent(self, event) -> None:
        super().showEvent(event)
        screen = QGuiApplication.primaryScreen()
        if screen:  # диалог всегда на основном экране
            self.adjustSize()
            self.move(screen.availableGeometry().center() - self.rect().center())
        self.activateWindow()
