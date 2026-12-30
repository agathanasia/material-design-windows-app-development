"""Вкладка «Сеть»: адаптеры, VPN, прокси."""

from __future__ import annotations

import logging

from PySide6.QtCore import QTimer, Signal
from PySide6.QtWidgets import QLineEdit, QVBoxLayout, QWidget

from ..network_manager import Adapter, NetworkSnapshot, Proxy, VpnProfile
from .dialogs import confirm
from .widgets import Card, Switch, button, chip, clear_layout, label, row, scroll_page, set_chip
from .workers import run_async

log = logging.getLogger("network")


class NetworkPage(QWidget):
    message = Signal(str, bool)
    state_changed = Signal(str, str)  # VPN, прокси

    def __init__(self, config, manager):
        super().__init__()
        self.config = config
        self.manager = manager
        self.snapshot = NetworkSnapshot()
        self.loading = False
        self.pending = False
        self.proxy_dirty = False

        outer = QVBoxLayout(self)
        outer.setContentsMargins(0, 0, 0, 0)
        area, layout = scroll_page()
        outer.addWidget(area)

        # ---- адаптеры
        adapters = Card()
        self.loading_chip = chip("Загрузка…", "warning")
        adapters.body.addLayout(row(label("Сетевые адаптеры", "headline"), None, self.loading_chip))
        self.enable_all = button("Включить все физические", "filled", self.enable_physical)
        self.disable_virtual_button = button("Отключить виртуальные", "tonal", self.disable_virtual)
        adapters.body.addLayout(row(self.enable_all, self.disable_virtual_button,
                                    button("Обновить список", "text", self.refresh), None))
        self.adapter_list = QVBoxLayout()
        self.adapter_list.setSpacing(8)
        adapters.body.addLayout(self.adapter_list)
        layout.addWidget(adapters)

        # ---- VPN
        vpn = Card()
        self.vpn_chip = chip("…")
        vpn.body.addLayout(row(label("VPN", "headline"), None, self.vpn_chip))
        self.vpn_list = QVBoxLayout()
        self.vpn_list.setSpacing(8)
        vpn.body.addLayout(self.vpn_list)
        layout.addWidget(vpn)

        # ---- прокси
        proxy = Card()
        self.proxy_switch = Switch()
        self.proxy_switch.setAccessibleName("Системный прокси")
        self.proxy_switch.clicked.connect(self.toggle_proxy)
        self.proxy_chip = chip("…")
        proxy.body.addLayout(row(label("Системный прокси", "headline"), None,
                                 self.proxy_chip, self.proxy_switch))
        self.server_edit = self._field(proxy, "Сервер (адрес:порт)", "127.0.0.1:8080")
        self.override_edit = self._field(proxy, "Исключения (через ;)", "localhost;127.*;<local>")
        self.pac_edit = self._field(proxy, "Скрипт автонастройки (PAC), если есть", "http://…/proxy.pac")
        self.restore_button = button("Восстановить прежний", "text", self.restore_proxy)
        proxy.body.addLayout(row(button("Применить", "filled", self.apply_proxy),
                                 button("Сбросить системный прокси", "danger", self.reset_proxy),
                                 self.restore_button, None))
        proxy.body.addWidget(label("WinHTTP (службы Windows) — только просмотр", "title"))
        self.winhttp_label = label("—", "muted", wrap=True)
        proxy.body.addWidget(self.winhttp_label)
        proxy.body.addWidget(label("Переменные окружения", "title"))
        self.env_label = label("—", "muted", wrap=True)
        proxy.body.addWidget(self.env_label)
        layout.addWidget(proxy)
        layout.addStretch(1)

    def _field(self, card: Card, title: str, placeholder: str) -> QLineEdit:
        card.body.addWidget(label(title, "muted"))
        edit = QLineEdit()
        edit.setPlaceholderText(placeholder)
        edit.textEdited.connect(lambda _: setattr(self, "proxy_dirty", True))
        card.body.addWidget(edit)
        return edit

    # ---- загрузка ---------------------------------------------------
    def refresh(self) -> None:
        if self.loading:
            self.pending = True  # обновим ещё раз после текущего запроса
            return
        self.loading = True
        self.loading_chip.show()
        run_async(self.manager.snapshot, self._loaded, self._load_failed)

    def _load_finished(self) -> None:
        self.loading = False
        self.loading_chip.hide()
        if self.pending:
            self.pending = False
            self.refresh()

    def _load_failed(self, error: Exception) -> None:
        self.message.emit(f"Не удалось обновить сеть: {error}", True)
        self._load_finished()

    def _loaded(self, snapshot: NetworkSnapshot) -> None:
        self.snapshot = snapshot
        self.render()
        for error in snapshot.errors:
            self.message.emit(error, True)
        self._load_finished()

    # ---- отображение ------------------------------------------------
    def render(self) -> None:
        snap = self.snapshot
        clear_layout(self.adapter_list)
        for adapter in snap.adapters:
            self.adapter_list.addWidget(self._adapter_row(adapter))
        if not snap.adapters:
            self.adapter_list.addWidget(label("Адаптеры не найдены.", "muted"))

        clear_layout(self.vpn_list)
        active = snap.active_vpn
        set_chip(self.vpn_chip, "Активен" if active else "Не подключён",
                 "success" if active else "neutral")
        for profile in snap.vpn:
            self.vpn_list.addWidget(self._vpn_row(profile))
        if not snap.vpn:
            self.vpn_list.addWidget(label(
                "Профилей Windows VPN нет. Добавить: Параметры → Сеть и Интернет → VPN.",
                "muted", wrap=True))
        detected = [f"адаптер «{a.name}» — {a.status_text.lower()}" for a in snap.adapters if a.is_vpn]
        detected += [f"{name} — программа запущена" for name in snap.processes]
        if detected:
            self.vpn_list.addWidget(label("Обнаружено по адаптерам и процессам (эвристика)", "title"))
            self.vpn_list.addWidget(label("\n".join(detected), wrap=True))

        proxy = snap.proxy
        self.proxy_switch.set_state(proxy.enabled)
        set_chip(self.proxy_chip, "Включён" if proxy.enabled else ("PAC" if proxy.pac else "Выключен"),
                 "success" if proxy.enabled or proxy.pac else "neutral")
        if not self.proxy_dirty:  # не затираем то, что пользователь печатает
            self.server_edit.setText(proxy.server)
            self.override_edit.setText(proxy.override)
            self.pac_edit.setText(proxy.pac)
        self.restore_button.setVisible(bool(self.config["proxy_backup"]))
        self.winhttp_label.setText(snap.winhttp or "—")
        self.env_label.setText("\n".join(f"{k}: {v}" for k, v in snap.env.items()) or "Не заданы")

        vpn_text = "VPN: " + (", ".join(active) if active else "нет")
        proxy_text = "Прокси: " + (proxy.server if proxy.enabled else "PAC" if proxy.pac else "выкл.")
        self.state_changed.emit(vpn_text, proxy_text)

    def _adapter_row(self, adapter: Adapter) -> Card:
        card = Card("row", padding=14, spacing=6)
        switch = Switch()
        switch.set_state(adapter.enabled)
        switch.setEnabled(adapter.status != "Not Present")
        switch.setAccessibleName(f"Адаптер {adapter.name}")
        switch.clicked.connect(lambda on, a=adapter: self.toggle_adapter(a, on))
        tone = {"Up": "success", "Disabled": "error"}.get(adapter.status, "neutral")
        texts = QVBoxLayout()
        texts.setSpacing(4)
        name = label(adapter.name, "title", wrap=True)
        texts.addWidget(name)
        details = adapter.description
        if adapter.ips:
            details += " · IP " + ", ".join(adapter.ips)
        if adapter.status == "Up" and adapter.speed:
            details += f" · {adapter.speed}"
        texts.addWidget(label(details, "muted", wrap=True))
        texts.addLayout(row(chip(adapter.kind, "warning" if adapter.is_vpn else "neutral"),
                            chip(adapter.status_text, tone), None, spacing=6))
        line = row(texts, switch, spacing=14)
        line.setStretch(0, 1)
        card.body.addLayout(line)
        return card

    def _vpn_row(self, profile: VpnProfile) -> Card:
        card = Card("row", padding=14)
        texts = QVBoxLayout()
        texts.addWidget(label(profile.name, "title"))
        texts.addWidget(label(profile.server, "muted", wrap=True))
        state = chip("Подключён" if profile.connected else "Отключён",
                     "success" if profile.connected else "neutral")
        if profile.connected:
            action = button("Отключить", "danger", lambda: self._run(
                lambda: self.manager.vpn_disconnect(profile), f"VPN «{profile.name}» отключён."))
        else:
            action = button("Подключить", "filled", lambda: self._run(
                lambda: self.manager.vpn_connect(profile), f"Подключение «{profile.name}» запрошено."))
        line = row(texts, state, action)
        line.setStretch(0, 1)
        card.body.addLayout(line)
        return card

    # ---- действия ---------------------------------------------------
    def _run(self, fn, success: str) -> None:
        self.setEnabled(False)

        def done(_):
            self.setEnabled(True)
            self.message.emit(success, False)
            QTimer.singleShot(1200, self.refresh)

        def failed(error):
            self.setEnabled(True)
            self.message.emit(f"Windows отклонила операцию: {error}", True)
            self.refresh()

        run_async(fn, done, failed)

    def toggle_adapter(self, adapter: Adapter, enabled: bool) -> None:
        if not enabled and adapter.physical and adapter.status == "Up":
            if not confirm(self, "Отключить адаптер?",
                           f"«{adapter.name}» сейчас используется. Соединение пропадёт "
                           "(при работе по удалённому рабочему столу — вместе с сеансом).",
                           "Отключить", danger=True):
                self.render()
                return
        self._run(lambda: self.manager.set_adapters([adapter.guid], enabled),
                  f"{adapter.name}: {'включён' if enabled else 'отключён'}.")

    def enable_physical(self) -> None:
        targets = [a for a in self.snapshot.adapters if a.physical and a.status == "Disabled"]
        if not targets:
            self.message.emit("Все физические адаптеры уже включены.", False)
            return
        self._run(lambda: self.manager.set_adapters([a.guid for a in targets], True),
                  f"Включено адаптеров: {len(targets)}.")

    def disable_virtual(self) -> None:
        targets = [a for a in self.snapshot.adapters if not a.physical and a.enabled]
        if not targets:
            self.message.emit("Включённых виртуальных адаптеров нет.", False)
            return
        names = "\n".join(f"• {a.name}" for a in targets)
        if confirm(self, "Отключить виртуальные адаптеры?",
                   f"{names}\n\nVPN, виртуальные машины, WSL и Docker могут потерять сеть.",
                   "Отключить", danger=True):
            self._run(lambda: self.manager.set_adapters([a.guid for a in targets], False),
                      f"Отключено адаптеров: {len(targets)}.")

    def _form(self, enabled: bool) -> Proxy:
        return Proxy(enabled, self.server_edit.text(), self.override_edit.text(), self.pac_edit.text())

    def _write_proxy(self, proxy: Proxy, success: str) -> None:
        try:
            self.manager.write_proxy(proxy)
        except Exception as exc:  # noqa: BLE001 — реестр может быть закрыт политикой
            log.error("Прокси не изменён: %s", exc)
            self.message.emit(f"Прокси не изменён: {exc}", True)
            self.proxy_switch.set_state(self.snapshot.proxy.enabled)
            return
        self.proxy_dirty = False
        self.message.emit(success, False)
        self.refresh()

    def toggle_proxy(self, enabled: bool) -> None:
        self._write_proxy(self._form(enabled), "Прокси включён." if enabled else "Прокси выключен.")

    def apply_proxy(self) -> None:
        self._write_proxy(self._form(self.proxy_switch.isChecked()), "Настройки прокси сохранены.")

    def reset_proxy(self) -> None:
        if not confirm(self, "Сбросить системный прокси?",
                       "Прокси будет выключен, адрес, исключения и PAC-скрипт удалены. "
                       "Прежние значения сохранятся для восстановления.", "Сбросить", danger=True):
            return
        old = self.snapshot.proxy
        if old.server or old.pac:
            self.config["proxy_backup"] = {"enabled": old.enabled, "server": old.server,
                                           "override": old.override, "pac": old.pac}
            self.config.save()
        self._write_proxy(Proxy(), "Системный прокси сброшен.")

    def restore_proxy(self) -> None:
        backup = self.config["proxy_backup"]
        if backup:
            self.proxy_dirty = False
            self._write_proxy(Proxy(**backup), "Прежние настройки прокси восстановлены.")
