"""Главное окно: шапка, Navigation Rail, страницы, строка статуса."""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import QObject, Qt, QTimer, Signal
from PySide6.QtGui import QGuiApplication
from PySide6.QtWidgets import (QApplication, QFrame, QHBoxLayout, QMainWindow, QPlainTextEdit,
                               QStackedWidget, QVBoxLayout, QWidget)

from .. import APP_NAME
from ..logger import LOG_FORMAT, log_path
from ..winutil import IS_WINDOWS, is_admin
from . import theme
from .monitor_page import MonitorPage
from .network_page import NetworkPage
from .widgets import NavButton, Segmented, Snackbar, app_icon, button, chip, label, row


class _LogSignal(QObject):
    text = Signal(str)


class _LogBridge(logging.Handler):
    """Передаёт записи logging в UI из любого потока.

    Сигнал вынесен в отдельный QObject: метод Handler.emit конфликтует с QObject.emit.
    """

    def __init__(self):
        super().__init__()
        self.signal = _LogSignal()
        self.setFormatter(logging.Formatter(LOG_FORMAT, "%H:%M:%S"))

    def emit(self, record: logging.LogRecord) -> None:
        try:
            self.signal.text.emit(self.format(record))
        except RuntimeError:  # окно уже закрыто
            pass


class MainWindow(QMainWindow):
    def __init__(self, config, display, network):
        super().__init__()
        self.config = config
        self.setWindowTitle(APP_NAME)
        self.setWindowIcon(app_icon())

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)
        outer = QVBoxLayout(root)
        outer.setContentsMargins(0, 0, 0, 0)
        outer.setSpacing(0)

        # ---- шапка
        themes = Segmented([("auto", "Авто"), ("light", "Светлая"), ("dark", "Тёмная")], config["theme"])
        themes.changed.connect(self.set_theme)
        header = row(label(APP_NAME, "headline"),
                     chip("Администратор" if is_admin() else "Без прав администратора",
                          "success" if is_admin() else "error"),
                     None, themes, spacing=14)
        header.setContentsMargins(24, 14, 24, 10)
        outer.addLayout(header)

        # ---- навигация и страницы
        self.monitor_page = MonitorPage(config, display)
        self.network_page = NetworkPage(config, network)
        self.log_view = QPlainTextEdit()
        self.log_view.setReadOnly(True)
        self.log_view.setMaximumBlockCount(1000)
        log_page = QWidget()
        log_layout = QVBoxLayout(log_page)
        log_layout.setContentsMargins(8, 4, 20, 16)
        log_layout.addWidget(label(str(log_path()), "muted", wrap=True))
        log_layout.addWidget(self.log_view, 1)
        log_layout.addLayout(row(button("Открыть папку логов", "tonal", self.open_logs),
                                 button("Копировать всё", "text", self.copy_log), None))

        self.stack = QStackedWidget()
        rail = QFrame()
        rail.setObjectName("rail")
        rail_layout = QVBoxLayout(rail)
        rail_layout.setContentsMargins(8, 6, 8, 6)
        rail_layout.setSpacing(6)
        self.nav: list[NavButton] = []
        for index, (icon, text, page) in enumerate((
                ("monitor", "Монитор", self.monitor_page),
                ("network", "Сеть", self.network_page),
                ("log", "Журнал", log_page))):
            nav = NavButton(icon, text)
            nav.clicked.connect(lambda _=False, i=index: self.open_page(i))
            rail_layout.addWidget(nav)
            self.stack.addWidget(page)
            self.nav.append(nav)
        self.nav[0].setChecked(True)
        rail_layout.addStretch(1)
        middle = QHBoxLayout()
        middle.setContentsMargins(0, 0, 0, 0)
        middle.addWidget(rail)
        middle.addWidget(self.stack, 1)
        outer.addLayout(middle, 1)

        # ---- строка статуса
        status = QFrame()
        status.setObjectName("statusbar")
        self.screen_status = chip("Экран: …", "primary")
        self.vpn_status = chip("VPN: …")
        self.proxy_status = chip("Прокси: …")
        bar = QHBoxLayout(status)
        bar.setContentsMargins(16, 6, 16, 6)
        for widget in (self.screen_status, self.vpn_status, self.proxy_status):
            widget.setMinimumWidth(60)
            bar.addWidget(widget)
        bar.addStretch(1)
        bar.addWidget(button("Обновить состояние", "tonal", self.refresh_all))
        outer.addWidget(status)

        self.snackbar = Snackbar(root)
        for page in (self.monitor_page, self.network_page):
            page.message.connect(self.snackbar.show_message)
        self.monitor_page.state_changed.connect(self.screen_status.setText)
        self.network_page.state_changed.connect(self._network_status)

        self.log_bridge = _LogBridge()
        self.log_bridge.signal.text.connect(self.log_view.appendPlainText)
        logging.getLogger().addHandler(self.log_bridge)

        # мониторы подключают/отключают извне (Win+P, кабель) — обновляемся с задержкой
        self.screen_timer = QTimer(self)
        self.screen_timer.setSingleShot(True)
        self.screen_timer.timeout.connect(self.monitor_page.refresh)
        app = QApplication.instance()
        app.screenAdded.connect(lambda _: self.screen_timer.start(1500))
        app.screenRemoved.connect(lambda _: self.screen_timer.start(1500))
        app.primaryScreenChanged.connect(lambda _: self.screen_timer.start(1500))

        self._fit_to_screen()

    def _fit_to_screen(self) -> None:
        """Окно должно помещаться даже на 1366×768 с масштабом 125 %."""
        available = QGuiApplication.primaryScreen().availableGeometry()
        self.setMinimumSize(min(820, available.width()), min(520, available.height() - 40))
        self.resize(min(1040, available.width() - 40), min(760, available.height() - 60))

    def _network_status(self, vpn: str, proxy: str) -> None:
        for widget, text in ((self.vpn_status, vpn), (self.proxy_status, proxy)):
            widget.setText(text if len(text) <= 34 else text[:33] + "…")
            widget.setToolTip(text)

    def open_page(self, index: int) -> None:
        self.stack.setCurrentIndex(index)
        self.nav[index].setChecked(True)

    def set_theme(self, mode: str) -> None:
        self.config["theme"] = mode
        self.config.save()
        theme.apply_theme(QApplication.instance(), mode)

    def refresh_all(self) -> None:
        self.monitor_page.refresh()
        self.network_page.refresh()

    def open_logs(self) -> None:
        if IS_WINDOWS and log_path().parent.exists():
            os.startfile(log_path().parent)  # noqa: S606

    def copy_log(self) -> None:
        QGuiApplication.clipboard().setText(self.log_view.toPlainText())
        self.snackbar.show_message("Журнал скопирован в буфер обмена.")

    def showEvent(self, event) -> None:
        theme.set_title_bar(self)
        super().showEvent(event)

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        if self.snackbar.isVisible():
            self.snackbar.reposition()

    def closeEvent(self, event) -> None:
        if self.monitor_page.busy:  # не закрываемся посреди переключения
            event.ignore()
            self.snackbar.show_message("Дождитесь окончания переключения экранов.")
            return
        logging.getLogger().removeHandler(self.log_bridge)
        event.accept()

    def keyPressEvent(self, event) -> None:
        if event.key() == Qt.Key_F5:
            self.refresh_all()
        else:
            super().keyPressEvent(event)
