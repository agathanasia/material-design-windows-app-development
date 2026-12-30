"""Генерирует app.ico из кода — в репозитории не нужны бинарные файлы."""

import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

from PySide6.QtWidgets import QApplication  # noqa: E402

from mc.ui.widgets import app_icon  # noqa: E402

app = QApplication([])
if not app_icon().pixmap(256, 256).save(str(ROOT / "app.ico"), "ICO"):
    sys.exit("Не удалось создать app.ico")
print("app.ico created")
