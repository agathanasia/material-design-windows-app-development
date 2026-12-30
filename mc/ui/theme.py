"""Цветовые токены Material 3 Expressive и таблица стилей Qt."""

from __future__ import annotations

import ctypes

from PySide6.QtGui import QColor, QPalette
from PySide6.QtWidgets import QApplication, QWidget

from ..winutil import IS_WINDOWS

LIGHT = {
    "surface": "#FEF7FF", "container": "#F3EDF7", "container_high": "#E8E0EE",
    "on_surface": "#1D1B20", "on_variant": "#49454F", "outline": "#79747E",
    "outline_variant": "#CAC4D0", "primary": "#6442D6", "on_primary": "#FFFFFF",
    "primary_container": "#E9DDFF", "on_primary_container": "#22005D",
    "secondary_container": "#E8DEF8", "on_secondary_container": "#1D192B",
    "tertiary_container": "#FFD8E4", "on_tertiary_container": "#31111D",
    "success_container": "#C4EFCB", "on_success_container": "#07210F",
    "error": "#B3261E", "error_container": "#F9DEDC", "on_error_container": "#410E0B",
}
DARK = {
    "surface": "#141218", "container": "#211F26", "container_high": "#2F2C36",
    "on_surface": "#E6E0E9", "on_variant": "#CAC4D0", "outline": "#938F99",
    "outline_variant": "#49454F", "primary": "#CFBCFF", "on_primary": "#371E73",
    "primary_container": "#4F378B", "on_primary_container": "#EADDFF",
    "secondary_container": "#4A4458", "on_secondary_container": "#E8DEF8",
    "tertiary_container": "#633B48", "on_tertiary_container": "#FFD8E4",
    "success_container": "#1F5130", "on_success_container": "#C4EFCB",
    "error": "#F2B8B5", "error_container": "#8C1D18", "on_error_container": "#F9DEDC",
}

colors: dict[str, str] = dict(LIGHT)
is_dark = False


def color(name: str) -> QColor:
    return QColor(colors[name])


def mix(a: str, b: str, ratio: float) -> str:
    """Слой состояния MD3: цвет a с наложением цвета b."""
    ca, cb = QColor(a), QColor(b)
    return QColor(
        round(ca.red() + (cb.red() - ca.red()) * ratio),
        round(ca.green() + (cb.green() - ca.green()) * ratio),
        round(ca.blue() + (cb.blue() - ca.blue()) * ratio),
    ).name()


def system_prefers_dark() -> bool:
    if not IS_WINDOWS:
        return False
    import winreg

    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,
                            r"Software\Microsoft\Windows\CurrentVersion\Themes\Personalize") as key:
            return winreg.QueryValueEx(key, "AppsUseLightTheme")[0] == 0
    except OSError:
        return False


def _button(variant: str, background: str, foreground: str) -> str:
    sel = f'QPushButton[variant="{variant}"]'
    base = colors["surface"] if background == "transparent" else background
    return (
        f"{sel} {{ background: {background}; color: {foreground}; }}"
        f"{sel}:hover {{ background: {mix(base, foreground, 0.09)}; border-radius: 14px; }}"
        f"{sel}:pressed {{ background: {mix(base, foreground, 0.18)}; border-radius: 9px; }}"
    )


def build_qss() -> str:
    c = colors
    buttons = (
        _button("filled", c["primary"], c["on_primary"])
        + _button("tonal", c["secondary_container"], c["on_secondary_container"])
        + _button("text", "transparent", c["primary"])
        + _button("danger", c["error_container"], c["on_error_container"])
    )
    cards = "".join(
        f'QFrame[card="{tone}"] {{ background: {bg}; border-radius: {radius}px; }}'
        f'QFrame[card="{tone}"] QLabel {{ color: {fg}; }}'
        for tone, bg, fg, radius in (
            ("plain", c["container"], c["on_surface"], 28),
            ("hero", c["primary_container"], c["on_primary_container"], 40),
            ("row", c["surface"], c["on_surface"], 20),
            ("active", c["tertiary_container"], c["on_tertiary_container"], 28),
        )
    )
    return f"""
    QWidget {{ font-family: "Segoe UI", "Open Sans"; font-size: 10pt; color: {c['on_surface']}; }}
    QMainWindow, QDialog, QWidget#root, QWidget#page {{ background: {c['surface']}; }}
    QScrollArea, QScrollArea > QWidget > QWidget#page {{ border: none; }}
    QLabel {{ background: transparent; }}
    {cards}
    QLabel[role="display"] {{ font-size: 26pt; font-weight: 800; }}
    QLabel[role="headline"] {{ font-size: 18pt; font-weight: 800; }}
    QLabel[role="title"] {{ font-size: 12pt; font-weight: 700; }}
    QFrame QLabel[role="muted"], QLabel[role="muted"] {{ color: {c['on_variant']}; font-size: 9pt; }}
    QLabel[chip] {{ border-radius: 12px; padding: 0 11px; font-size: 9pt; font-weight: 600;
                    min-height: 24px; max-height: 24px; }}
    QFrame QLabel[chip="neutral"], QLabel[chip="neutral"] {{ background: {c['container_high']}; color: {c['on_variant']}; }}
    QFrame QLabel[chip="primary"], QLabel[chip="primary"] {{ background: {c['primary']}; color: {c['on_primary']}; }}
    QFrame QLabel[chip="success"], QLabel[chip="success"] {{ background: {c['success_container']}; color: {c['on_success_container']}; }}
    QFrame QLabel[chip="warning"], QLabel[chip="warning"] {{ background: {c['tertiary_container']}; color: {c['on_tertiary_container']}; }}
    QFrame QLabel[chip="error"], QLabel[chip="error"] {{ background: {c['error_container']}; color: {c['on_error_container']}; }}

    QPushButton {{ border: 2px solid transparent; border-radius: 19px; min-height: 34px; padding: 0 16px; font-weight: 700; }}
    {buttons}
    QPushButton:focus {{ border-color: {c['outline']}; }}
    QPushButton:disabled {{ background: {c['container_high']}; color: {c['outline']}; }}
    QPushButton[segment="true"] {{ background: transparent; color: {c['on_surface']}; border: 1px solid {c['outline_variant']};
        border-radius: 17px; min-height: 32px; padding: 0 14px; }}
    QPushButton[segment="true"]:hover {{ background: {c['container_high']}; }}
    QPushButton[segment="true"]:checked {{ background: {c['secondary_container']}; color: {c['on_secondary_container']};
        border-color: {c['secondary_container']}; }}

    QLineEdit, QComboBox {{ background: {c['surface']}; border: 1px solid {c['outline_variant']}; border-radius: 12px;
        min-height: 36px; padding: 0 12px; selection-background-color: {c['primary']}; selection-color: {c['on_primary']}; }}
    QLineEdit:hover, QComboBox:hover {{ border-color: {c['on_surface']}; }}
    QLineEdit:focus, QComboBox:focus {{ border: 2px solid {c['primary']}; }}
    QComboBox::drop-down {{ border: none; width: 30px; }}
    QComboBox QAbstractItemView {{ background: {c['container']}; border: 1px solid {c['outline_variant']};
        selection-background-color: {c['secondary_container']}; selection-color: {c['on_secondary_container']}; outline: none; }}
    QPlainTextEdit {{ background: {c['container']}; border: none; border-radius: 24px; padding: 14px;
        font-family: "Consolas", "DejaVu Sans Mono"; font-size: 9pt; }}

    QFrame#statusbar {{ background: {c['container']}; }}
    QFrame#rail {{ background: {c['surface']}; }}
    QFrame#snackbar {{ background: {c['on_surface']}; border-radius: 16px; }}
    QFrame#snackbar QLabel {{ color: {c['surface']}; }}
    QFrame#snackbar[error="true"] {{ background: {c['error_container']}; }}
    QFrame#snackbar[error="true"] QLabel {{ color: {c['on_error_container']}; }}

    QScrollBar:vertical {{ background: transparent; width: 12px; margin: 2px; }}
    QScrollBar::handle:vertical {{ background: {c['outline_variant']}; border-radius: 4px; min-height: 40px; }}
    QScrollBar::handle:vertical:hover {{ background: {c['outline']}; }}
    QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
    QScrollBar::add-page:vertical, QScrollBar::sub-page:vertical {{ background: none; }}
    QToolTip {{ background: {c['on_surface']}; color: {c['surface']}; border: none; padding: 6px; }}
    """


def set_title_bar(window: QWidget) -> None:
    """Тёмный заголовок окна в Windows 10 (атрибут DWM 20, на старых сборках — 19)."""
    if not IS_WINDOWS:
        return
    value = ctypes.c_int(int(is_dark))
    hwnd = ctypes.c_void_p(int(window.winId()))
    for attribute in (20, 19):
        if ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd, attribute, ctypes.byref(value), 4) == 0:
            break


def apply_theme(app: QApplication, mode: str) -> None:
    global is_dark
    is_dark = mode == "dark" or (mode == "auto" and system_prefers_dark())
    colors.clear()
    colors.update(DARK if is_dark else LIGHT)

    palette = QPalette()
    for role, name in (
        (QPalette.Window, "surface"), (QPalette.Base, "surface"), (QPalette.Button, "container"),
        (QPalette.WindowText, "on_surface"), (QPalette.Text, "on_surface"),
        (QPalette.ButtonText, "on_surface"), (QPalette.Highlight, "primary"),
        (QPalette.HighlightedText, "on_primary"), (QPalette.PlaceholderText, "outline"),
    ):
        palette.setColor(role, color(name))
    app.setPalette(palette)
    app.setStyleSheet(build_qss())
    for widget in app.topLevelWidgets():
        set_title_bar(widget)
        widget.update()
