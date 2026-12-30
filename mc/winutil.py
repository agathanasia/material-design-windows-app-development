"""Мелкие помощники Windows: права администратора, запуск процессов, PowerShell."""

from __future__ import annotations

import ctypes
import logging
import os
import subprocess
import sys

log = logging.getLogger("system")

IS_WINDOWS = sys.platform == "win32"
CREATE_NO_WINDOW = 0x08000000


class CommandError(RuntimeError):
    pass


def is_admin() -> bool:
    if not IS_WINDOWS:
        return False
    try:
        return bool(ctypes.windll.shell32.IsUserAnAdmin())
    except OSError:
        return False


def relaunch_as_admin() -> bool:
    """Перезапускает приложение с запросом UAC. True — новый процесс запущен."""
    if not IS_WINDOWS:
        return False
    if getattr(sys, "frozen", False):
        args = sys.argv[1:]
    else:
        args = [os.path.abspath(sys.argv[0]), *sys.argv[1:]]
    params = subprocess.list2cmdline(args)
    result = ctypes.windll.shell32.ShellExecuteW(None, "runas", sys.executable, params, None, 1)
    return result > 32


def run(args: list[str], timeout: int = 30, encoding: str = "utf-8",
        env: dict | None = None) -> tuple[int, str, str]:
    """Запускает программу без консольного окна и возвращает (код, stdout, stderr)."""
    try:
        proc = subprocess.run(
            args,
            capture_output=True,
            timeout=timeout,
            env={**os.environ, **env} if env else None,
            creationflags=CREATE_NO_WINDOW if IS_WINDOWS else 0,
            stdin=subprocess.DEVNULL,
        )
    except subprocess.TimeoutExpired as exc:
        raise CommandError(f"Команда {args[0]} не ответила за {timeout} с") from exc
    except OSError as exc:
        raise CommandError(f"Не удалось запустить {args[0]}: {exc}") from exc
    return (
        proc.returncode,
        proc.stdout.decode(encoding, errors="replace").strip(),
        proc.stderr.decode(encoding, errors="replace").strip(),
    )


def powershell(script: str, env: dict | None = None, timeout: int = 45) -> str:
    """Выполняет скрипт PowerShell. Пользовательские значения передаются ТОЛЬКО через env."""
    exe = os.path.join(os.environ.get("SystemRoot", r"C:\Windows"),
                       "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    prefix = (
        "$ProgressPreference='SilentlyContinue';"
        "$ErrorActionPreference='Stop';"
        "[Console]::OutputEncoding=[System.Text.Encoding]::UTF8;"
    )
    code, out, err = run(
        [exe, "-NoLogo", "-NoProfile", "-NonInteractive", "-Command", prefix + script],
        timeout=timeout,
        env=env,
    )
    if code != 0:
        message = err.splitlines()[0] if err else out or f"код выхода {code}"
        raise CommandError(message)
    return out
