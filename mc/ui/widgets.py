"""Собственные компоненты: Switch, карточки, навигация, значки, snackbar."""

from __future__ import annotations

from PySide6.QtCore import (Property, QEasingCurve, QPointF, QPropertyAnimation, QRectF,
                            QSize, Qt, QTimer, Signal)
from PySide6.QtGui import QIcon, QPainter, QPen, QPixmap
from PySide6.QtWidgets import (QAbstractButton, QComboBox, QFrame, QHBoxLayout, QLabel,
                               QPushButton, QScrollArea, QVBoxLayout, QWidget)

from . import theme


# ---------------------------------------------------------------- значки (без файлов)
def draw_icon(p: QPainter, name: str, rect: QRectF, colour) -> None:
    p.save()
    p.translate(rect.x(), rect.y())
    p.scale(rect.width() / 24, rect.height() / 24)
    p.setPen(QPen(colour, 2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
    p.setBrush(Qt.NoBrush)
    if name == "monitor":
        p.drawRoundedRect(QRectF(2.5, 4, 19, 13), 3, 3)
        p.drawLine(QPointF(8, 21), QPointF(16, 21))
        p.drawLine(QPointF(12, 17), QPointF(12, 21))
    elif name == "network":
        p.drawEllipse(QRectF(3, 3, 18, 18))
        p.drawEllipse(QRectF(8, 3, 8, 18))
        p.drawLine(QPointF(3, 12), QPointF(21, 12))
    elif name == "log":
        p.drawRoundedRect(QRectF(5, 3, 14, 18), 3, 3)
        for y in (8, 12, 16):
            p.drawLine(QPointF(9, y), QPointF(15, y))
    p.restore()


def app_icon() -> QIcon:
    icon = QIcon()
    for size in (16, 24, 32, 48, 64, 128, 256):
        pixmap = QPixmap(size, size)
        pixmap.fill(Qt.transparent)
        p = QPainter(pixmap)
        p.setRenderHint(QPainter.Antialiasing)
        p.setPen(Qt.NoPen)
        p.setBrush(theme.QColor("#6442D6"))
        p.drawRoundedRect(QRectF(0, 0, size, size), size * 0.3, size * 0.3)
        draw_icon(p, "monitor", QRectF(size * 0.14, size * 0.14, size * 0.72, size * 0.72),
                  theme.QColor("#FFFFFF"))
        p.end()
        icon.addPixmap(pixmap)
    return icon


# ---------------------------------------------------------------- переключатель MD3
class Switch(QAbstractButton):
    """Переключатель MD3: дорожка, растущий бегунок и значок ✓ / ✕.

    clicked — только действия пользователя; set_state() меняет вид без сигнала.
    """

    def __init__(self, large: bool = False, parent: QWidget | None = None):
        super().__init__(parent)
        self.setCheckable(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.scale = 1.85 if large else 1.0
        self.setFixedSize(round(56 * self.scale), round(36 * self.scale))
        self._pos = 0.0
        self._anim = QPropertyAnimation(self, b"position", self)
        self._anim.setDuration(260)
        self._anim.setEasingCurve(QEasingCurve.OutBack)  # «пружинистое» движение Expressive
        self.toggled.connect(self._animate)

    def _get_pos(self) -> float:
        return self._pos

    def _set_pos(self, value: float) -> None:
        self._pos = value
        self.update()

    position = Property(float, _get_pos, _set_pos)

    def _animate(self, checked: bool) -> None:
        self._anim.stop()
        self._anim.setStartValue(self._pos)
        self._anim.setEndValue(1.0 if checked else 0.0)
        self._anim.start()

    def set_state(self, checked: bool) -> None:
        self.blockSignals(True)
        self.setChecked(checked)
        self.blockSignals(False)
        self._anim.stop()
        self._set_pos(1.0 if checked else 0.0)

    def sizeHint(self) -> QSize:
        return self.size()

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        p.scale(self.scale, self.scale)
        if not self.isEnabled():
            p.setOpacity(0.4)
        on = self.isChecked()
        track = QRectF(2, 2, 52, 32)
        p.setPen(Qt.NoPen if on else QPen(theme.color("outline"), 2))
        p.setBrush(theme.color("primary") if on else theme.color("container_high"))
        p.drawRoundedRect(track.adjusted(1, 1, -1, -1), 15, 15)

        center = QPointF(18 + 20 * self._pos, 18)
        p.setPen(Qt.NoPen)
        if self.underMouse() or self.hasFocus():
            halo = theme.color("primary" if on else "on_surface")
            halo.setAlpha(36)
            p.setBrush(halo)
            p.drawEllipse(center, 18, 18)
        radius = 14 if self.isDown() else 12 if on else 10
        thumb = theme.color("on_primary" if on else "outline")
        p.setBrush(thumb)
        p.drawEllipse(center, radius, radius)

        mark = theme.color("primary" if on else "container_high")
        p.setPen(QPen(mark, 2.2, Qt.SolidLine, Qt.RoundCap, Qt.RoundJoin))
        x, y = center.x(), center.y()
        if on:
            p.drawPolyline([QPointF(x - 5, y), QPointF(x - 1.5, y + 3.5), QPointF(x + 5, y - 3.5)])
        else:
            p.drawLine(QPointF(x - 3, y - 3), QPointF(x + 3, y + 3))
            p.drawLine(QPointF(x + 3, y - 3), QPointF(x - 3, y + 3))


# ---------------------------------------------------------------- навигация
class NavButton(QAbstractButton):
    """Пункт Navigation Rail: пилюля-индикатор под значком."""

    def __init__(self, icon: str, text: str):
        super().__init__()
        self.icon_name = icon
        self.setText(text)
        self.setCheckable(True)
        self.setAutoExclusive(True)
        self.setCursor(Qt.PointingHandCursor)
        self.setAttribute(Qt.WA_Hover)
        self.setFixedSize(92, 70)

    def paintEvent(self, _event) -> None:
        p = QPainter(self)
        p.setRenderHint(QPainter.Antialiasing)
        checked = self.isChecked()
        pill = QRectF(14, 4, 64, 36)
        p.setPen(Qt.NoPen)
        if checked:
            p.setBrush(theme.color("secondary_container"))
            p.drawRoundedRect(pill, 18, 18)
        elif self.underMouse() or self.hasFocus():
            p.setBrush(theme.color("container_high"))
            p.drawRoundedRect(pill, 18, 18)
        fg = theme.color("on_secondary_container" if checked else "on_variant")
        draw_icon(p, self.icon_name, QRectF(34, 10, 24, 24), fg)
        font = self.font()
        font.setPointSizeF(9.5)
        font.setBold(checked)
        p.setFont(font)
        p.setPen(theme.color("on_surface"))
        p.drawText(QRectF(0, 45, 92, 22), Qt.AlignCenter, self.text())


class Segmented(QWidget):
    """Сегментированная кнопка (выбор темы)."""

    changed = Signal(str)

    def __init__(self, options: list[tuple[str, str]], current: str):
        super().__init__()
        layout = QHBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(4)
        for key, text in options:
            button = QPushButton(text)
            button.setProperty("segment", True)
            button.setCheckable(True)
            button.setAutoExclusive(True)
            button.setChecked(key == current)
            button.setCursor(Qt.PointingHandCursor)
            button.clicked.connect(lambda _=False, k=key: self.changed.emit(k))
            layout.addWidget(button)


# ---------------------------------------------------------------- базовые блоки
class Card(QFrame):
    def __init__(self, tone: str = "plain", padding: int = 22, spacing: int = 12):
        super().__init__()
        self.setProperty("card", tone)
        self.body = QVBoxLayout(self)
        self.body.setContentsMargins(padding, padding, padding, padding)
        self.body.setSpacing(spacing)

    def set_tone(self, tone: str) -> None:
        self.setProperty("card", tone)
        for widget in (self, *self.findChildren(QLabel)):
            restyle(widget)


class NoWheelCombo(QComboBox):
    """Колесо мыши прокручивает страницу, а не меняет выбранный монитор."""

    def wheelEvent(self, event) -> None:
        event.ignore()


def restyle(widget: QWidget) -> None:
    widget.style().unpolish(widget)
    widget.style().polish(widget)


def label(text: str, role: str = "", wrap: bool = False) -> QLabel:
    widget = QLabel(text)
    widget.setTextFormat(Qt.PlainText)  # имена адаптеров/мониторов не интерпретируются как HTML
    if role:
        widget.setProperty("role", role)
    widget.setWordWrap(wrap)
    return widget


def chip(text: str, tone: str = "neutral") -> QLabel:
    widget = label(text)
    widget.setProperty("chip", tone)
    return widget


def set_chip(widget: QLabel, text: str, tone: str) -> None:
    widget.setText(text)
    widget.setProperty("chip", tone)
    restyle(widget)


def button(text: str, variant: str = "tonal", on_click=None) -> QPushButton:
    widget = QPushButton(text)
    widget.setProperty("variant", variant)
    widget.setCursor(Qt.PointingHandCursor)
    if on_click:
        widget.clicked.connect(lambda _=False: on_click())
    return widget


def row(*items, spacing: int = 10) -> QHBoxLayout:
    """Горизонтальный ряд; None = растяжка."""
    layout = QHBoxLayout()
    layout.setSpacing(spacing)
    for item in items:
        if item is None:
            layout.addStretch(1)
        elif isinstance(item, QWidget):
            layout.addWidget(item)
        else:
            layout.addLayout(item)
    return layout


def clear_layout(layout) -> None:
    while layout.count():
        item = layout.takeAt(0)
        if item.widget():
            item.widget().hide()
            item.widget().deleteLater()
        elif item.layout():
            clear_layout(item.layout())


def scroll_page() -> tuple[QScrollArea, QVBoxLayout]:
    area = QScrollArea()
    area.setWidgetResizable(True)
    area.setHorizontalScrollBarPolicy(Qt.ScrollBarAlwaysOff)
    page = QWidget()
    page.setObjectName("page")
    layout = QVBoxLayout(page)
    layout.setContentsMargins(8, 4, 20, 20)
    layout.setSpacing(14)
    area.setWidget(page)
    return area, layout


class Snackbar(QFrame):
    """Всплывающее сообщение внизу окна."""

    def __init__(self, parent: QWidget):
        super().__init__(parent)
        self.setObjectName("snackbar")
        layout = QHBoxLayout(self)
        layout.setContentsMargins(20, 12, 8, 12)
        self.text = label("", wrap=True)
        close = button("Закрыть", "tonal", self.hide)
        layout.addWidget(self.text, 1)
        layout.addWidget(close)
        self.timer = QTimer(self)
        self.timer.setSingleShot(True)
        self.timer.timeout.connect(self.hide)
        self.hide()

    def show_message(self, message: str, error: bool = False) -> None:
        self.text.setText(message)
        self.setProperty("error", error)
        restyle(self)
        restyle(self.text)
        self.show()
        self.reposition()
        self.raise_()
        self.timer.start(12000 if error else 5000)

    def reposition(self) -> None:
        width = min(640, self.parentWidget().width() - 40)
        self.setFixedWidth(width)
        layout = self.layout()
        height = max(layout.heightForWidth(width), layout.sizeHint().height())
        self.setFixedHeight(height)
        self.move((self.parentWidget().width() - width) // 2, self.parentWidget().height() - height - 66)
