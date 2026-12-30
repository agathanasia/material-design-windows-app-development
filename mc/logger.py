"""Логирование в файл %APPDATA%\\MaterialControl\\logs\\app.log."""

from __future__ import annotations

import logging
import sys
from logging.handlers import RotatingFileHandler
from pathlib import Path

from .config import data_dir

LOG_FORMAT = "%(asctime)s  %(levelname)-7s  %(name)s: %(message)s"


def log_path() -> Path:
    return data_dir() / "logs" / "app.log"


def setup_logging() -> None:
    root = logging.getLogger()
    root.setLevel(logging.INFO)
    try:
        path = log_path()
        path.parent.mkdir(parents=True, exist_ok=True)
        handler = RotatingFileHandler(path, maxBytes=512_000, backupCount=3, encoding="utf-8")
        handler.setFormatter(logging.Formatter(LOG_FORMAT))
        root.addHandler(handler)
    except OSError as exc:  # нет прав на запись — приложение всё равно должно работать
        print(f"Не удалось открыть файл лога: {exc}", file=sys.stderr)

    def hook(exc_type, exc, tb):
        logging.getLogger("crash").critical("Необработанная ошибка", exc_info=(exc_type, exc, tb))

    sys.excepthook = hook
