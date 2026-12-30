"""Фоновые задачи, чтобы PowerShell и драйверы не «замораживали» окно."""

from __future__ import annotations

import logging

from PySide6.QtCore import QObject, QRunnable, QThreadPool, Signal

log = logging.getLogger("task")

_active: set["_Task"] = set()  # держим ссылки, пока сигналы не доставлены


class _Signals(QObject):
    done = Signal(object, object)  # (результат, исключение)


class _Task(QRunnable):
    def __init__(self, fn, on_success, on_error):
        super().__init__()
        self.setAutoDelete(False)
        self.fn, self.on_success, self.on_error = fn, on_success, on_error
        self.signals = _Signals()
        self.signals.done.connect(self._finish)  # вызовется в UI-потоке

    def run(self) -> None:
        try:
            self.signals.done.emit(self.fn(), None)
        except Exception as exc:  # noqa: BLE001 — любую ошибку показываем пользователю
            log.error("%s", exc, exc_info=True)
            self.signals.done.emit(None, exc)

    def _finish(self, result, error) -> None:
        _active.discard(self)
        if error is None:
            if self.on_success:
                self.on_success(result)
        elif self.on_error:
            self.on_error(error)


def run_async(fn, on_success=None, on_error=None) -> None:
    task = _Task(fn, on_success, on_error)
    _active.add(task)
    QThreadPool.globalInstance().start(task)
