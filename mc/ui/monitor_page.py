"""Вкладка «Монитор»."""

from __future__ import annotations

import logging
import os

from PySide6.QtCore import Qt, QTimer, Signal
from PySide6.QtWidgets import QDialog, QGridLayout, QLineEdit, QVBoxLayout, QWidget

from ..display_manager import DisplayError, Mode, Monitor, matches
from ..winutil import IS_WINDOWS
from .dialogs import KeepModeDialog, confirm
from .widgets import (Card, NoWheelCombo, Switch, button, chip, clear_layout, label, row,
                      scroll_page, set_chip)
from .workers import run_async

log = logging.getLogger("display")


class MonitorPage(QWidget):
    message = Signal(str, bool)      # текст, это ошибка
    state_changed = Signal(str)      # краткое описание для строки статуса

    def __init__(self, config, manager):
        super().__init__()
        self.config = config
        self.manager = manager
        self.monitors: list[Monitor] = []
        self.busy = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, layout = scroll_page()
        outer.addWidget(area)

        # ---- главный переключатель
        hero = Card("hero", padding=28)
        self.hero_title = label("Определяю мониторы…", "display", wrap=True)
        self.hero_text = label("", wrap=True)
        texts = QVBoxLayout()
        texts.addWidget(self.hero_title)
        texts.addWidget(self.hero_text)
        self.switch = Switch(large=True)
        self.switch.setAccessibleName("Режим двух экранов")
        self.switch.setEnabled(False)
        self.switch.clicked.connect(lambda checked: self.switch_to("A" if checked else "B"))
        top = row(texts, self.switch, spacing=24)
        top.setStretch(0, 1)
        hero.body.addLayout(top)
        self.state_chip = chip("…")
        hero.body.addLayout(row(self.state_chip, None))
        layout.addWidget(hero)

        # ---- карточки профилей
        self.profile_cards: dict[str, Card] = {}
        profiles = row(spacing=14)
        for key, title in (("A", "Режим A · 2 экрана"), ("B", "Режим B · 1 экран")):
            card = Card("plain", padding=20, spacing=6)
            card.body.addWidget(label(title, "title"))
            mode = self.manager.profile(config, key)
            card.body.addWidget(label(f"{mode.width}×{mode.height}", "headline"))
            card.body.addWidget(label(f"{mode.hz} Гц" + (" · второй отключён" if key == "B" else " · расширить")))
            card.body.addLayout(row(button("Применить", "tonal", lambda k=key: self.switch_to(k)), None))
            self.profile_cards[key] = card
            profiles.addWidget(card, 1)
        layout.addLayout(profiles)

        # ---- выбор мониторов
        picker = Card()
        picker.body.addWidget(label("Мои мониторы", "title"))
        picker.body.addWidget(label(
            "Если Windows нумерует дисплеи иначе, выберите их вручную. Выбор сохраняется "
            "по аппаратному идентификатору и переживает перезагрузку.", "muted", wrap=True))
        grid = QGridLayout()
        grid.setHorizontalSpacing(12)
        self.primary_combo, self.secondary_combo = NoWheelCombo(), NoWheelCombo()
        for column, (title, combo) in enumerate((("Первый (основной)", self.primary_combo),
                                                 ("Второй", self.secondary_combo))):
            grid.addWidget(label(title, "muted"), 0, column)
            grid.addWidget(combo, 1, column)
            grid.setColumnStretch(column, 1)
            combo.setMinimumContentsLength(16)
            combo.setSizeAdjustPolicy(NoWheelCombo.AdjustToMinimumContentsLengthWithIcon)
            combo.activated.connect(lambda _=0: self.save_selection())
        picker.body.addLayout(grid)
        picker.body.addLayout(row(
            button("Автоопределить / Сохранить текущие ID", "filled", self.autodetect),
            button("Перечитать", "text", self.refresh), None))
        self.monitor_list = QVBoxLayout()
        self.monitor_list.setSpacing(8)
        picker.body.addLayout(self.monitor_list)
        layout.addWidget(picker)

        # ---- безопасность
        safety = Card()
        self.confirm_switch = Switch()
        self.confirm_switch.set_state(bool(config["confirm_enabled"]))
        self.confirm_switch.setAccessibleName("Подтверждение с откатом")
        self.confirm_switch.clicked.connect(self._toggle_confirm)
        texts = QVBoxLayout()
        texts.addWidget(label("Подтверждение с автооткатом", "title"))
        texts.addWidget(label(
            f"Через {config['confirm_timeout']} с без ответа вернётся прежний режим — "
            "защита от чёрного экрана.", "muted", wrap=True))
        line = row(texts, self.confirm_switch)
        line.setStretch(0, 1)
        safety.body.addLayout(line)
        safety.body.addLayout(row(button("Открыть config.json", "text", self.open_config), None))
        layout.addWidget(safety)
        layout.addStretch(1)

    # ---- отображение ------------------------------------------------
    def refresh(self) -> None:
        if self.busy:
            return
        try:
            self.monitors = self.manager.list_monitors()
        except (DisplayError, OSError) as exc:
            log.error("Не удалось получить список мониторов: %s", exc)
            self.hero_title.setText("Мониторы недоступны")
            self.hero_text.setText(str(exc))
            self.state_changed.emit("Экран: неизвестно")
            return
        self.render()

    def render(self) -> None:
        state = self.manager.detect_state(self.monitors, self.config)
        active = [m for m in self.monitors if m.attached]
        summary = " + ".join(str(m.current) for m in active if m.current) or "нет активных экранов"

        self.switch.setEnabled(bool(self.monitors) and not self.busy)
        self.switch.set_state(state == "A")
        title = {"A": "Два экрана", "B": "Один экран"}.get(state, "Свой режим")
        self.hero_title.setText(title)
        self.hero_text.setText(f"Сейчас активно экранов: {len(active)} · {summary}")
        set_chip(self.state_chip,
                 {"A": "Режим A включён", "B": "Режим B включён"}.get(
                     state, "Не совпадает ни с одним профилем"),
                 "primary" if state in ("A", "B") else "warning")
        for key, card in self.profile_cards.items():
            card.set_tone("active" if key == state else "plain")
        current = [m.current for m in active if m.current]
        if not current:
            short = "нет"
        elif len(set(current)) == 1:
            mode = current[0]
            short = f"{len(current)} × {mode.width}×{mode.height} · {mode.hz} Гц"
        else:
            short = f"{len(current)} экрана, разные режимы"
        self.state_changed.emit(f"Экран: {short}")

        primary, secondary = self.manager.choose_targets(self.monitors, self.config)
        for combo, selected in ((self.primary_combo, primary), (self.secondary_combo, secondary)):
            combo.clear()
            for monitor in self.monitors:
                combo.addItem(self.manager.label(monitor, self.config), monitor.monitor_id)
            combo.setCurrentIndex(combo.findData(selected.monitor_id) if selected else -1)

        clear_layout(self.monitor_list)
        for monitor in self.monitors:
            self.monitor_list.addWidget(self._monitor_row(monitor))

    def _monitor_row(self, monitor: Monitor) -> Card:
        card = Card("row", padding=14, spacing=8)
        name = QLineEdit(self.config["monitors"]["names"].get(monitor.monitor_id, ""))
        name.setPlaceholderText(f"{monitor.name} — можно задать своё имя")
        name.editingFinished.connect(lambda m=monitor, w=name: self.rename(m, w.text()))
        status = chip("Активен" if monitor.attached else "Отключён",
                      "success" if monitor.attached else "neutral")
        items = [label(monitor.short_device, "title"), name, status]
        if monitor.primary:
            items.append(chip("Основной", "primary"))
        line = row(*items)
        line.setStretch(1, 1)
        card.body.addLayout(line)

        support = []
        for key in ("A", "B"):
            wanted: Mode = self.manager.profile(self.config, key)
            ok = any(matches(m, wanted) for m in monitor.modes)
            support.append(chip(f"{'✓' if ok else '✕'} {wanted}", "success" if ok else "error"))
        card.body.addLayout(row(*support, None))
        details = label(f"{monitor.adapter} · {monitor.monitor_id}", "muted", wrap=True)
        details.setTextInteractionFlags(Qt.TextSelectableByMouse)
        details.setMinimumWidth(100)
        card.body.addWidget(details)
        return card

    # ---- действия ---------------------------------------------------
    def rename(self, monitor: Monitor, text: str) -> None:
        names = self.config["monitors"]["names"]
        text = text.strip()
        if names.get(monitor.monitor_id, "") == text:
            return
        if text:
            names[monitor.monitor_id] = text
        else:
            names.pop(monitor.monitor_id, None)
        self.config.save()
        QTimer.singleShot(0, self.render)  # после выхода из обработчика поля ввода

    def save_selection(self) -> None:
        first, second = self.primary_combo.currentData(), self.secondary_combo.currentData()
        if first and first == second:
            self.message.emit("Первый и второй монитор должны различаться.", True)
            self.render()
            return
        self.config["monitors"]["primary_id"] = first or ""
        self.config["monitors"]["secondary_id"] = second or ""
        self.config.save()
        QTimer.singleShot(0, self.render)

    def autodetect(self) -> None:
        self.config["monitors"]["primary_id"] = ""
        self.config["monitors"]["secondary_id"] = ""
        self.refresh()
        primary, secondary = self.manager.choose_targets(self.monitors, self.config)
        if not primary:
            self.message.emit("Мониторы не обнаружены.", True)
            return
        self.config["monitors"]["primary_id"] = primary.monitor_id
        self.config["monitors"]["secondary_id"] = secondary.monitor_id if secondary else ""
        self.config.save()
        self.render()
        second = self.manager.label(secondary, self.config) if secondary else "не найден"
        self.message.emit(f"Сохранено. Первый: {self.manager.label(primary, self.config)}. "
                          f"Второй: {second}.", False)

    def _toggle_confirm(self, checked: bool) -> None:
        self.config["confirm_enabled"] = checked
        self.config.save()

    def open_config(self) -> None:
        self.config.save()
        if IS_WINDOWS:
            os.startfile(self.config.path.parent)  # noqa: S606

    def switch_to(self, key: str) -> None:
        if self.busy:
            return
        self.refresh()
        plan = self.manager.plan(key, self.monitors, self.config)
        if plan.errors:
            self.message.emit(" ".join(plan.errors), True)
            log.error("Режим %s: %s", key, " ".join(plan.errors))
            self.render()
            return
        for warning in plan.warnings:
            log.warning(warning)
        allow_fallback = False
        if plan.needs_fallback:
            text = "\n".join(plan.warnings) + (
                "\n\nПричиной может быть кабель (HDMI 1.4 / VGA), порт или драйвер. "
                "Применить ближайшие доступные режимы?")
            if not confirm(self, "Режим недоступен", text, "Применить ближайший"):
                self.render()
                return
            allow_fallback = True
        elif plan.warnings:
            self.message.emit("\n".join(plan.warnings), False)

        self._set_busy(True)
        run_async(lambda: self.manager.apply(plan, allow_fallback),
                  self._applied, self._failed)

    def _set_busy(self, busy: bool) -> None:
        self.busy = busy
        self.switch.setEnabled(not busy)
        for card in self.profile_cards.values():
            card.setEnabled(not busy)
        if busy:
            self.hero_title.setText("Переключаю…")

    def _applied(self, snapshot) -> None:
        # даём Windows и Qt время перестроить экраны, затем спрашиваем
        QTimer.singleShot(1200, lambda: self._ask_keep(snapshot))

    def _ask_keep(self, snapshot) -> None:
        keep = True
        if self.config["confirm_enabled"]:
            seconds = max(5, int(self.config["confirm_timeout"]))
            keep = KeepModeDialog(self.window(), seconds).exec() == QDialog.Accepted
        if not keep:
            try:
                self.manager.restore(snapshot)
                log.info("Режим не подтверждён, выполнен откат")
                self.message.emit("Возвращён прежний режим экрана.", False)
            except (DisplayError, OSError) as exc:
                log.error("Ошибка отката: %s", exc)
                self.message.emit(f"Не удалось вернуть режим: {exc}. Нажмите Win+P.", True)
        self._set_busy(False)
        QTimer.singleShot(800, self.refresh)

    def _failed(self, error: Exception) -> None:
        self._set_busy(False)
        self.refresh()
        self.message.emit(f"Windows отклонила переключение: {error}", True)
