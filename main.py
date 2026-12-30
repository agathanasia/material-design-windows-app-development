"""Точка входа MaterialControl.

Параметры:
  --no-elevate   не запрашивать права администратора (для разработки)
  --selftest     создать окно, прочитать мониторы и выйти (проверка сборки в CI)
"""

from __future__ import annotations

import logging
import os
import sys

from PySide6.QtCore import QLockFile
from PySide6.QtWidgets import QApplication, QMessageBox

from mc import APP_NAME, __version__
from mc.config import Config, data_dir
from mc.display_manager import DisplayManager
from mc.logger import setup_logging
from mc.network_manager import NetworkManager
from mc.ui import theme
from mc.ui.main_window import MainWindow
from mc.winutil import IS_WINDOWS, is_admin, relaunch_as_admin


def main() -> int:
    selftest = "--selftest" in sys.argv
    if IS_WINDOWS and not selftest and not is_admin() and "--no-elevate" not in sys.argv:
        # у .exe права запрашивает манифест; эта ветка — для запуска из исходников
        if relaunch_as_admin():
            return 0

    setup_logging()
    log = logging.getLogger("app")

    app = QApplication(sys.argv)
    app.setApplicationName(APP_NAME)
    app.setStyle("Fusion")

    data_dir().mkdir(parents=True, exist_ok=True)
    lock = QLockFile(os.path.join(str(data_dir()), "app.lock"))
    if not selftest and not lock.tryLock(100):
        QMessageBox.information(None, APP_NAME, "Приложение уже запущено.")
        return 0

    config = Config()
    theme.apply_theme(app, config["theme"])
    window = MainWindow(config, DisplayManager(), NetworkManager())
    log.info("%s %s запущен (администратор: %s)", APP_NAME, __version__,
             "да" if is_admin() else "нет")

    if selftest:
        try:
            window.monitor_page.refresh()
            app.processEvents()
        except Exception:  # noqa: BLE001 — в CI нужен код выхода, а не окно с ошибкой
            log.exception("Самопроверка не пройдена")
            return 1
        log.info("Самопроверка пройдена, мониторов: %d", len(window.monitor_page.monitors))
        return 0

    window.show()
    window.refresh_all()
    return app.exec()


if __name__ == "__main__":
    sys.exit(main())
