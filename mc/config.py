"""Настройки приложения в JSON: ID/имена мониторов, профили, тема."""

from __future__ import annotations

import copy
import json
import logging
import os
from pathlib import Path

log = logging.getLogger("config")

DEFAULTS: dict = {
    "theme": "auto",  # auto | light | dark
    "monitors": {
        "primary_id": "",    # интерфейсный путь монитора (стабилен между перезагрузками)
        "secondary_id": "",
        "names": {},         # monitor_id -> пользовательское имя
    },
    "profiles": {
        "A": {"width": 1920, "height": 1080, "hz": 100},
        "B": {"width": 1366, "height": 768, "hz": 60},
    },
    "confirm_enabled": True,
    "confirm_timeout": 15,
    "proxy_backup": None,
}


def data_dir() -> Path:
    base = os.environ.get("APPDATA") or str(Path.home() / ".config")
    return Path(base) / "MaterialControl"


def _merge(defaults: dict, loaded: dict) -> dict:
    """Накладывает сохранённые значения на значения по умолчанию, отбрасывая неверные типы."""
    result = copy.deepcopy(defaults)
    for key, value in loaded.items():
        base = result.get(key)
        if isinstance(base, dict):
            if isinstance(value, dict):
                result[key] = _merge(base, value) if base else dict(value)
        elif base is None or type(value) is type(base):
            result[key] = value
    return result


class Config:
    def __init__(self, path: Path | None = None):
        self.path = path or data_dir() / "config.json"
        self.data = copy.deepcopy(DEFAULTS)
        self.load()

    def load(self) -> None:
        if not self.path.exists():
            return
        try:
            loaded = json.loads(self.path.read_text(encoding="utf-8-sig"))
            if not isinstance(loaded, dict):
                raise ValueError("корень JSON должен быть объектом")
            self.data = _merge(DEFAULTS, loaded)
        except (OSError, ValueError) as exc:
            log.error("config.json повреждён (%s), используются настройки по умолчанию", exc)
            try:
                self.path.replace(self.path.with_suffix(".broken.json"))
            except OSError:
                pass

    def save(self) -> None:
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(self.data, ensure_ascii=False, indent=2), encoding="utf-8")
            tmp.replace(self.path)  # атомарная замена
        except OSError as exc:
            log.error("Не удалось сохранить настройки: %s", exc)

    def __getitem__(self, key: str):
        return self.data[key]

    def __setitem__(self, key: str, value) -> None:
        self.data[key] = value
